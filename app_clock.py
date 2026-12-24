"""
屏幕时间水印 - Screen Clock Watermark
像 Windows 未激活水印一样常驻屏幕角落的时钟。

特性:
  - 无边框 / 永远置顶 / 鼠标穿透 / 不进任务栏 / 不抢焦点
  - 崩溃自愈: 内部异常只记日志不退出，外层守护进程负责重启
  - 配置集中在 config.json
"""
import os
import sys
import time
import ctypes
import traceback
import datetime

from app_config import (APP_DIR, CONFIG_PATH, LOG_PATH, DEFAULT_CONFIG,
                        log, load_config, save_config)
import i18n


def _hex_luminance(h):
    """#RRGGBB → 相对亮度 Y（WCAG 定义）。"""
    h = (h or "#FFFFFF").strip().lstrip("#")
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except Exception:
        return 1.0
    def lin(c):
        x = c / 255.0
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast_ratio(y1, y2):
    hi, lo = max(y1, y2), min(y1, y2)
    return (hi + 0.05) / (lo + 0.05)


def format_date(now, lang, edge_right):
    """日期文案。中文按对齐方向排：对齐边是「里」，月份贴里、星期在外。
    贴右（右对齐）→ 周四 12月24日；贴左（左对齐）→ 12月24日 周四。"""
    week = i18n.t("week_%d" % now.weekday(), lang)
    mon = i18n.t("month_%d" % now.month, lang)
    if lang == "en":
        return "%s %d %s" % (mon, now.day, week)
    if lang == "ja":
        return "%s%d日 (%s)" % (mon, now.day, week)
    if edge_right:
        return "%s %s%d日" % (week, mon, now.day)
    return "%s%d日 %s" % (mon, now.day, week)


def _token_uiaccess():
    """查自己有没有 UIAccess 权限。有的话窗口天然就在更高合成层。

    注意别用 GetCurrentProcess()——它返回伪句柄，ctypes 默认按 32 位处理，
    在 64 位下会被截断，导致 OpenProcessToken 直接失败（这个坑踩过一次）。"""
    try:
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        h = k.OpenProcess(0x1000, False, k.GetCurrentProcessId())  # QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            tok = wintypes.HANDLE()
            if not adv.OpenProcessToken(h, 0x0008, ctypes.byref(tok)):
                return False
            try:
                val = wintypes.DWORD(0)
                sz = wintypes.DWORD(0)
                ok = adv.GetTokenInformation(tok, 26, ctypes.byref(val),
                                             ctypes.sizeof(val), ctypes.byref(sz))
                return bool(ok and val.value)
            finally:
                k.CloseHandle(tok)
        finally:
            k.CloseHandle(h)
    except Exception as e:
        log("检查 UIAccess 出错: %r" % (e,))
        return False


def acquire_single_instance():
    """命名互斥体：保证只有一个时钟在跑，不会叠出一堆。
    纯 ctypes 实现——打包时把 pywin32 排除了，win32event 根本 import 不到，
    老代码在 except 里 return True 放行，导致每个新进程都能画，越叠越多。"""
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL,
                                     wintypes.LPCWSTR]
        h = k32.CreateMutexW(None, False, "ScreenClockWatermark_Single")
        if not h:
            log("创建单实例互斥体失败，本次退出")
            return None
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(h)
            log("已有实例在运行，本次退出")
            return None
        return h  # 句柄留住，进程退出才释放
    except Exception as e:
        log("单实例检测异常: %r，本次退出" % (e,))
        return None


def run():
    log("===== 时钟进程启动 pid=%d =====" % os.getpid())
    log("配置文件: %s" % CONFIG_PATH)
    cfg = load_config()

    lock = acquire_single_instance()
    if lock is None:
        log("已有实例在运行，本次退出")
        return

    from PySide6.QtCore import Qt, QTimer, QRectF
    from PySide6.QtGui import (QPainter, QColor, QFont, QFontMetrics,
                               QFontDatabase, QGuiApplication, QPen)
    from PySide6.QtWidgets import QApplication, QWidget
    import win32_compat as win32gui   # 纯 ctypes，不依赖 mfc140u

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    def excepthook(exc_type, exc_value, exc_tb):
        log("未捕获异常: " + "".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
    sys.excepthook = excepthook

    def pick_font(families):
        available = set(QFontDatabase.families())
        for fam in families:
            if fam in available:
                return fam
        return families[-1]

    class Clock(QWidget):
        def __init__(self, conf):
            super().__init__(None)
            self.cfg = conf
            self.last_sec = None
            self._last_geo = None
            self._band_luma = {"time": None, "date": None}
            base = "dark" if not conf.get("auto_contrast") else None
            self._theme_time = base
            self._theme_date = base
            self._protect_time = False   # 时间压到复杂背景：自动加粗描边护字
            self._protect_date = False

            self.setWindowFlags(
                Qt.FramelessWindowHint
                | Qt.WindowStaysOnTopHint
                | Qt.Tool
                | Qt.WindowTransparentForInput
                | Qt.WindowDoesNotAcceptFocus
                | Qt.NoDropShadowWindowHint
            )
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            self.setWindowOpacity(max(0.2, min(1.0, float(self.cfg["opacity"]))))

            self._build_fonts()
            self._resize_to_content()
            self._place()
            # 上次选择「暂时隐藏」的话，起来也保持藏住
            if conf.get("hidden"):
                self.hide()
            else:
                self.show()
            # 注意: 不要手改 GWL_EXSTYLE / 反复 SetWindowPos。
            # Qt 的窗口 flags 已经把 LAYERED / TRANSPARENT / TOOLWINDOW / NOACTIVATE 都设好了，
            # 再插手会把半透明图层搞坏，窗口会变成"存在但画不出来"。

            self.tick = QTimer(self)
            self.tick.setInterval(200)
            self.tick.timeout.connect(self._safe_tick)
            self.tick.start()

            self.guard = QTimer(self)
            self.guard.setInterval(2000)
            self.guard.timeout.connect(self._safe_guard)
            self.guard.start()

            QTimer.singleShot(350, self._sample_background)
            QTimer.singleShot(700, self._apply_band)

        def _apply_band(self):
            """UIAccess 生效时，窗口本身就在更高的合成层（ZBID_UIACCESS），
            普通置顶窗口压不住它。这里只确认权限状态并记一行清楚的日志。"""
            if getattr(self, "_band_done", False):
                return
            self._band_done = True
            try:
                ui = _token_uiaccess()
                if ui:
                    log("UIAccess 已获得：窗口在高层，能压住全屏和置顶窗口")
                    # 个别系统要显式落位；失败也不影响，默认就在这层
                    try:
                        from ctypes import wintypes
                        user32 = ctypes.WinDLL("user32")
                        user32.SetWindowBand.restype = wintypes.BOOL
                        user32.SetWindowBand(wintypes.HWND(int(self.winId())), None, 2)
                    except Exception:
                        pass
                else:
                    log("UIAccess 未获得：按普通置顶运行（压不住置顶的全屏窗口）")
            except Exception as e:
                log("检查 UIAccess 失败: %r" % (e,))

            # 盯着 config.json，改完自动生效，不用重启
            self._cfg_mtime = self._mtime()
            self.watch = QTimer(self)
            self.watch.setInterval(600)
            self.watch.timeout.connect(self._watch_config)
            self.watch.start()

            self._reload_timer = QTimer(self)
            self._reload_timer.setSingleShot(True)
            self._reload_timer.setInterval(220)
            self._reload_timer.timeout.connect(self._reload)

        # ---------------------------------------------------------- 热重载
        def _mtime(self):
            try:
                return os.path.getmtime(CONFIG_PATH)
            except Exception:
                return 0

        def _watch_config(self):
            try:
                mt = self._mtime()
                if mt and mt != self._cfg_mtime:
                    self._cfg_mtime = mt
                    # 拖动滑块会连续写很多次，这里等它停下来再重载一次
                    self._reload_timer.start()
            except Exception as e:
                log("监听配置失败: %r" % (e,))

        def _reload(self):
            try:
                new = load_config()
                self.cfg = new
                self._build_fonts()
                self._resize_to_content()
                self._place()
                op = max(0.2, min(1.0, float(new["opacity"])))
                if abs(op - self.windowOpacity()) > 0.01:
                    self.setWindowOpacity(op)
                self._band_luma = {"time": None, "date": None}
                base = "dark" if not new.get("auto_contrast") else None
                self._theme_time = base
                self._theme_date = base
                self._protect_time = False
                self._protect_date = False
                # 暂时隐藏：勾上就藏起来，进程和守护都不受影响
                if new.get("hidden"):
                    self.hide()
                else:
                    self.show()
                self.update()
                self._sample_background()
            except Exception as e:
                log("配置重载失败: %r" % (e,))

        def _build_fonts(self):
            wmap = {
                "thin": QFont.Thin, "light": QFont.Light, "regular": QFont.Normal,
                "medium": QFont.Medium, "bold": QFont.Bold, "black": QFont.Black,
            }
            # 优先鸿蒙开源字体（六档字重齐全），没装就退回系统自带
            fam = pick_font(["HarmonyOS Sans", "Bahnschrift", "DIN Alternate",
                             "Segoe UI Variable Display", "Segoe UI",
                             "Microsoft YaHei UI"])
            self.f_time = QFont(fam, 1)
            self.f_time.setPixelSize(int(self.cfg["time_size"]))
            self.f_time.setWeight(wmap.get(self.cfg.get("time_weight"), QFont.Bold))
            self.f_time.setStyleStrategy(QFont.PreferAntialias)

            lang = self.cfg.get("language") or i18n.detect_lang()
            if lang == "ja":
                fam2 = pick_font(["HarmonyOS Sans SC", "Yu Gothic UI", "Meiryo",
                                  "Microsoft YaHei UI"])
            elif lang == "en":
                fam2 = pick_font(["HarmonyOS Sans", "Segoe UI", "Bahnschrift",
                                  "Microsoft YaHei UI"])
            else:
                fam2 = pick_font(["HarmonyOS Sans SC", "Microsoft YaHei UI",
                                  "Segoe UI", "Bahnschrift"])
            self.f_date = QFont(fam2, 1)
            self.f_date.setPixelSize(int(self.cfg["date_size"]))
            self.f_date.setWeight(wmap.get(self.cfg.get("date_weight"), QFont.Normal))

        def _edge_right(self):
            """时钟靠屏幕哪边，文字就朝哪边对齐。靠右返回 True。"""
            pos = self.cfg.get("position", "bottom-right")
            if pos in ("top-right", "bottom-right"):
                return True
            if pos in ("top-left", "bottom-left"):
                return False
            # 自定义位置：看窗口落在屏幕哪半边
            try:
                screen = QGuiApplication.primaryScreen()
                if screen is not None:
                    cx = self.cfg.get("custom_x")
                    if cx is None:
                        cx = screen.availableGeometry().right()
                    return float(cx) >= screen.availableGeometry().center().x()
            except Exception:
                pass
            return True

        def _texts(self, now):
            if self.cfg["hour12"]:
                t = now.strftime("%I:%M:%S" if self.cfg["show_seconds"] else "%I:%M").lstrip("0")
                ap = "AM" if now.hour < 12 else "PM"
                tm = "%s %s" % (t, ap)
            else:
                tm = now.strftime("%H:%M:%S" if self.cfg["show_seconds"] else "%H:%M")
            lang = self.cfg.get("language") or i18n.detect_lang()
            return tm, format_date(now, lang, self._edge_right())

        def _resize_to_content(self):
            fm_t = QFontMetrics(self.f_time)
            fm_d = QFontMetrics(self.f_date)
            dt = self._texts(datetime.datetime.now())[1]
            self.w_time = fm_t.horizontalAdvance("00:00:00" if self.cfg["show_seconds"] else "00:00")
            w_date = fm_d.horizontalAdvance(dt)
            has_date = bool(self.cfg["show_date"])
            self.txt_w = max(self.w_time, w_date if has_date else 0)
            self.h_time = fm_t.height()
            self.h_date = fm_d.height() if has_date else 0
            self.gap = 1 if has_date else 0

            pad_x = int(self.cfg["pad_x"])
            pad_y = int(self.cfg["pad_y"])
            w = self.txt_w + pad_x * 2
            h = self.h_time + self.h_date + self.gap + pad_y * 2
            self.setFixedSize(int(w), int(h))

        def _place(self):
            screen = QGuiApplication.primaryScreen()
            if screen is None:
                return
            geo = screen.availableGeometry()
            pos = self.cfg["position"]
            mx, my = int(self.cfg["margin_x"]), int(self.cfg["margin_y"])
            w, h = self.width(), self.height()
            if pos == "custom" and self.cfg["custom_x"] is not None:
                x, y = int(self.cfg["custom_x"]), int(self.cfg["custom_y"])
            elif pos == "bottom-left":
                x, y = geo.left() + mx, geo.bottom() - h - my
            elif pos == "top-right":
                x, y = geo.right() - w - mx, geo.top() + my
            elif pos == "top-left":
                x, y = geo.left() + mx, geo.top() + my
            else:
                x, y = geo.right() - w - mx, geo.bottom() - h - my
            self.move(int(x), int(y))

        # ---------------------------------------------------------- 背景感知
        def _grab_stats(self, x, y, w, h):
            """抓窗口外面一小块做统计（外围兜底用）。"""
            try:
                return win32gui.grab_stats(x, y, w, h)
            except Exception:
                return None

        def _glyph_mask(self):
            """画一张和窗口等大的遮罩：字形 + 描边滚过的地方记 1，其余 0。
            采样时把这些像素剔掉，剩下的才是文字背后真正露出来的背景。"""
            from PySide6.QtGui import QImage, QPainterPath
            w, h = self.width(), self.height()
            img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
            img.fill(0)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(QPen(QColor(255, 255, 255), 10.0))   # 连描边带抗锯齿一起盖住
            p.setBrush(QColor(255, 255, 255))
            now = datetime.datetime.now()
            tm, dt = self._texts(now)
            pad_y = int(self.cfg["pad_y"])
            fm = QFontMetrics(self.f_time)
            x = self._line_x(fm.horizontalAdvance(tm))
            y = pad_y + (self.h_time - fm.height()) / 2.0 + fm.ascent()
            path = QPainterPath()
            path.addText(x, y, self.f_time, tm)
            p.drawPath(path)
            if self.cfg["show_date"]:
                fm2 = QFontMetrics(self.f_date)
                x2 = self._line_x(fm2.horizontalAdvance(dt))
                top2 = pad_y + self.h_time + self.gap
                y2 = top2 + (self.h_date - fm2.height()) / 2.0 + fm2.ascent()
                path2 = QPainterPath()
                path2.addText(x2, y2, self.f_date, dt)
                p.drawPath(path2)
            p.end()
            raw = bytes(img.constBits())
            mask = bytearray(w * h)
            for i in range(w * h):
                j = i * 4
                if raw[j] or raw[j + 1] or raw[j + 2]:
                    mask[i] = 1
            return mask

        def _decide_band(self, key, st):
            """一行字单独判色：背景均匀就按综合分 50/55/61 滞后；
            忽明忽暗就按深浅两端的最差对比度选深字/白字，并自动开描边保护。"""
            luma = st["light"]
            dirty = st["dark"] >= 0.04 and st["bright"] >= 0.15
            cur = getattr(self, "_theme_" + key)
            if dirty:
                # 深底是黑图案、亮底是浅色：谁压在对方的极端上更跳就用谁——
                # 白字在暗元素上的对比度 vs 深字在亮底上的对比度
                y_dark = _hex_luminance(self.cfg.get("fg_light", "#171B22"))
                y_white = _hex_luminance(self.cfg.get("fg", "#FFFFFF"))
                face_white = _contrast_ratio(y_white, st["y_lo"])
                face_dark = _contrast_ratio(y_dark, st["y_hi"])
                want = "dark" if face_white >= face_dark else "light"
                if cur and want != cur:
                    a, b = ((face_white, face_dark) if want == "dark"
                            else (face_dark, face_white))
                    if a < b * 1.15:
                        want = cur
                protect = True
            else:
                protect = False
                prev = self._band_luma.get(key)
                if prev is not None and abs(luma - prev) < 7:
                    want = cur or "dark"
                else:
                    if cur == "light":
                        want = "dark" if luma < 50 else "light"
                    elif cur == "dark":
                        want = "light" if luma > 61 else "dark"
                    else:
                        want = "light" if luma >= 55 else "dark"
            self._band_luma[key] = luma
            changed = False
            if getattr(self, "_theme_" + key) != want:
                setattr(self, "_theme_" + key, want)
                changed = True
            if getattr(self, "_protect_" + key) != protect:
                setattr(self, "_protect_" + key, protect)
                changed = True
            if changed:
                self.update()

        def _ring_fallback(self, key):
            """字把区域遮得太满、样本不够时兜底：外围 8 区合成一份统计。"""
            x, y = self.x(), self.y()
            w, h = self.width(), self.height()
            hw, hh = w // 2, h // 2
            zones = [
                (x + 4, y - 12, hw - 6, 8), (x + hw, y - 12, hw - 4, 8),
                (x + 4, y + h + 4, hw - 6, 8), (x + hw, y + h + 4, hw - 4, 8),
                (x - 12, y + 4, 8, hh - 6), (x - 12, y + hh, 8, hh - 4),
                (x + w + 4, y + 4, 8, hh - 6), (x + w + 4, y + hh, 8, hh - 4),
            ]
            screen = QGuiApplication.primaryScreen()
            if screen is None:
                return
            geo = screen.geometry()
            stats = []
            for zx, zy, zw, zh in zones:
                zx = max(geo.left(), zx)
                zy = max(geo.top(), zy)
                zw = min(geo.right() + 1, zx + zw) - zx
                zh = min(geo.bottom() + 1, zy + zh) - zy
                if zw < 3 or zh < 3:
                    continue
                st = self._grab_stats(zx, zy, zw, zh)
                if st:
                    stats.append(st)
            if not stats:
                return
            n = sum(s["n"] for s in stats)
            merged = {
                "light": sum(s["light"] * s["n"] for s in stats) / n,
                "dark": sum(s["dark"] * s["n"] for s in stats) / n,
                "bright": sum(s["bright"] * s["n"] for s in stats) / n,
                "spread": max(s["spread"] for s in stats),
                "y_lo": min(s["y_lo"] for s in stats),
                "y_hi": max(s["y_hi"] for s in stats),
                "n": n,
            }
            self._decide_band(key, merged)

        def _sample_background(self):
            """自动判定，全自动选深字/白字，不用人管。

            直接抓窗口整块（连自己画的字一起），按字形遮罩把文字和描边
            占的像素剔掉，剩下的才是字背后真正露出来的背景；上下两行各
            算各的，时间压在黑图案上就自己变白，日期在白底上照旧深色。
            """
            if not self.cfg.get("auto_contrast"):
                self._protect_time = self._protect_date = False
                return
            try:
                x, y = self.x(), self.y()
                w, h = self.width(), self.height()
                mask = self._glyph_mask()
                split_y = int(self.cfg["pad_y"]) + self.h_time + self.gap + 2
                top, bot = win32gui.grab_band_stats(x, y, w, h, mask, split_y)
                if top is not None:
                    self._decide_band("time", top)
                else:
                    self._ring_fallback("time")
                if self.cfg["show_date"]:
                    if bot is not None:
                        self._decide_band("date", bot)
                    else:
                        self._ring_fallback("date")
            except Exception as e:
                log("背景采样失败: %r" % (e,))

        def _line_x(self, text_w):
            """朝时钟靠的那一边对齐：贴右贴右内边距，贴左贴左内边距。"""
            pad = int(self.cfg.get("pad_x", 20))
            if self._edge_right():
                return float(self.width() - pad - text_w)
            return float(pad)

        def _draw(self, p, top, height, text, font, color, theme, protect):
            """底板越淡，文字就越需要轮廓撑着——描边比投影更抗背景干扰。"""
            from PySide6.QtGui import QPainterPath
            fm = QFontMetrics(font)
            tw = fm.horizontalAdvance(text)
            x = self._line_x(tw)
            y = top + (height - fm.height()) / 2.0 + fm.ascent()

            path = QPainterPath()
            path.addText(x, y, font, text)

            sa = int(self.cfg["shadow_alpha"])
            ow = float(self.cfg.get("outline_width", 0) or 0)
            if self.cfg["style"] == "watermark" and ow <= 0:
                ow = 1.8
            if protect:
                # 背景花：描边加强一档，保证字跨在深浅两种底上都分得开
                sa = max(sa, 200)
                ow = max(ow, 2.4)

            if sa > 0 and ow > 0:
                # 由外到内三层描边，越靠外越淡，形成一圈渐隐的暗边。
                # 深底用黑边托白字，浅底用白边托深字。
                if theme == "light":
                    oc = QColor(255, 255, 255, max(1, int(sa * 0.55)))
                    oc2 = QColor(255, 255, 255, max(1, int(sa * 0.30)))
                    oc3 = QColor(255, 255, 255, max(1, int(sa * 0.14)))
                else:
                    oc = QColor(0, 0, 0, max(1, sa))
                    oc2 = QColor(0, 0, 0, max(1, int(sa * 0.42)))
                    oc3 = QColor(0, 0, 0, max(1, int(sa * 0.20)))
                p.setBrush(Qt.NoBrush)
                for pen, mult in ((oc3, 3.0), (oc2, 2.0), (oc, 1.1)):
                    p.setPen(QPen(pen, ow * mult))
                    p.drawPath(path)
            elif sa > 0:
                shadow = QPainterPath(path)
                shadow.translate(0, 1)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, sa))
                p.drawPath(shadow)

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(color))
            p.drawPath(path)

        def paintEvent(self, ev):
            try:
                p = QPainter(self)
                p.setRenderHint(QPainter.Antialiasing, True)
                p.setRenderHint(QPainter.TextAntialiasing, True)

                now = datetime.datetime.now()
                tm, dt = self._texts(now)
                pad_x = int(self.cfg["pad_x"])
                pad_y = int(self.cfg["pad_y"])
                radius = float(self.cfg["corner_radius"])

                bg_alpha = 0 if self.cfg["style"] == "watermark" else int(self.cfg["bg_alpha"])
                if bg_alpha > 0:
                    bg = QColor(self.cfg["bg"])
                    bg.setAlpha(bg_alpha)
                    p.setPen(QPen(QColor(255, 255, 255, 18), 1))
                    p.setBrush(bg)
                    p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1),
                                      radius, radius)

                top = pad_y
                tt = self._theme_time or "dark"
                td = self._theme_date or tt
                fg_c = self.cfg["fg_light"] if tt == "light" else self.cfg["fg"]
                sub_c = self.cfg["sub_fg_light"] if td == "light" else self.cfg["sub_fg"]

                self._draw(p, top, self.h_time, tm, self.f_time, fg_c,
                           tt, self._protect_time)

                if self.cfg["show_date"]:
                    self._draw(p, top + self.h_time + self.gap, self.h_date,
                               dt, self.f_date, sub_c, td, self._protect_date)

                p.end()
            except Exception as e:
                log("绘制失败: %r" % (e,))

        def _safe_tick(self):
            try:
                now = datetime.datetime.now()
                sec = now.second if self.cfg["show_seconds"] else now.minute
                if sec != self.last_sec:
                    self.last_sec = sec
                    self.update()
            except Exception as e:
                log("刷新失败: %r" % (e,))

        def _safe_guard(self):
            """防被藏起来（比如按了显示桌面）、防换分辨率后错位。"""
            try:
                hwnd = int(self.winId())
                # 用户主动「暂时隐藏」时不去把窗口拽回来
                if self.cfg.get("hidden"):
                    return
                if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
                    self.show()
                # 注: 试过 raise_ / SetWindowPos 定期重提，对"自己也是置顶"的全屏窗口无效——
                # 两个 topmost 窗口之间，后插入的就在上面，重设 topmost 不改变同组顺序。
                screen = QGuiApplication.primaryScreen()
                if screen is not None:
                    geo = screen.availableGeometry()
                    key = (geo.width(), geo.height(), geo.x(), geo.y())
                    if self._last_geo != key:
                        self._last_geo = key
                        self._place()
                self._sample_background()
                # 反过来盯着守护：它要是自己挂了，这边给拉起来
                try:
                    from app_guard import ensure_guard
                    ensure_guard()
                except Exception:
                    pass
            except Exception as e:
                log("守护检查失败: %r" % (e,))

    clock = Clock(cfg)
    if not cfg.get("hidden"):
        clock.show()

    def _selfcheck():
        try:
            hwnd = int(clock.winId())
            log("自检 hwnd=%s visible=%s rect=%s size=%s" % (
                hwnd, win32gui.IsWindowVisible(hwnd),
                win32gui.GetWindowRect(hwnd), clock.size()))
        except Exception as e:
            log("自检失败: %r" % (e,))

    QTimer.singleShot(1200, _selfcheck)
    log("时钟已启动")
    sys.exit(app.exec())
