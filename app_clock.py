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
import math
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


def screen_scale(screen):
    """按目标屏幕的逻辑宽度算 UI 缩放：1920 逻辑宽（1080P@100%）为 1.0。

    用逻辑宽度而不是物理像素——4K 开 200% 缩放时逻辑宽仍是 1920，
    系统已经把像素放大过一次，这里不会再放大第二次；4K 只开 100% 时
    逻辑宽 3840，就自动放大到 2 倍；2K@100% 放大到 1.33 倍。
    """
    try:
        w = float(screen.size().width())
    except Exception:
        return 1.0
    if w <= 0:
        return 1.0
    return max(0.8, min(2.2, round(w / 1920.0, 2)))


def screen_class(screen):
    """按物理分辨率归类：4K / 2K / 1080P / 720P。"""
    try:
        dpr = float(screen.devicePixelRatio() or 1.0)
        w = int(round(screen.size().width() * dpr))
        h = int(round(screen.size().height() * dpr))
    except Exception:
        return "1080P"
    if w >= 3800 or h >= 2100:
        return "4K"
    if w >= 2500 or h >= 1400:
        return "2K"
    if w >= 1900 or h >= 1060:
        return "1080P"
    return "720P"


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
            # 整行状态：时间、日期各一份 {theme, level, luma, tex, hue}
            self._line_cells = {"time": None, "date": None}
            self._line_last = {"time": None, "date": None}   # 上一帧整行统计
            self._line_dyn = {"time": 0, "date": 0}          # 连续变化计数（动态场景锁色）
            self._collide = False                            # 时钟压在别的应用窗口上
            self._scale = 1.0                                # 按目标屏幕分辨率折算的缩放
            self._pad_x = int(conf.get("pad_x", 20))
            self._pad_y = int(conf.get("pad_y", 12))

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
                self._line_cells = {"time": None, "date": None}
                self._line_last = {"time": None, "date": None}
                self._line_dyn = {"time": 0, "date": 0}
                self._collide = False
                # 暂时隐藏：勾上就藏起来，进程和守护都不受影响
                if new.get("hidden"):
                    self.hide()
                else:
                    self.show()
                self.update()
                self._sample_background()
            except Exception as e:
                log("配置重载失败: %r" % (e,))

        def _target_screen(self):
            """配置选中的屏幕；下标越界就退回第一块屏。"""
            screens = QGuiApplication.screens()
            if not screens:
                return QGuiApplication.primaryScreen()
            try:
                idx = int(self.cfg.get("screen", 0) or 0)
            except Exception:
                idx = 0
            if idx < 0 or idx >= len(screens):
                idx = 0
            return screens[idx]

        def _build_fonts(self):
            screen = self._target_screen()
            self._scale = screen_scale(screen)
            sc = self._scale
            wmap = {
                "thin": QFont.Thin, "light": QFont.Light, "regular": QFont.Normal,
                "medium": QFont.Medium, "bold": QFont.Bold, "black": QFont.Black,
            }
            # 优先鸿蒙开源字体（六档字重齐全），没装就退回系统自带
            fam = pick_font(["HarmonyOS Sans", "Bahnschrift", "DIN Alternate",
                             "Segoe UI Variable Display", "Segoe UI",
                             "Microsoft YaHei UI"])
            self.f_time = QFont(fam, 1)
            self.f_time.setPixelSize(max(8, int(round(int(self.cfg["time_size"]) * sc))))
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
            self.f_date.setPixelSize(max(6, int(round(int(self.cfg["date_size"]) * sc))))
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
                screen = self._target_screen()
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

            pad_x = int(round(int(self.cfg["pad_x"]) * self._scale))
            pad_y = int(round(int(self.cfg["pad_y"]) * self._scale))
            self._pad_x = pad_x
            self._pad_y = pad_y
            w = self.txt_w + pad_x * 2
            h = self.h_time + self.h_date + self.gap + pad_y * 2
            self.setFixedSize(int(w), int(h))

        def _place(self):
            screen = self._target_screen()
            if screen is None:
                return
            geo = screen.availableGeometry()
            pos = self.cfg["position"]
            mx = int(round(int(self.cfg["margin_x"]) * self._scale))
            my = int(round(int(self.cfg["margin_y"]) * self._scale))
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
        def _glyph_mask(self):
            """画一张和窗口等大的遮罩：字形 + 描边滚过的地方记 1，其余 0。
            采样时把这些像素剔掉，剩下的才是文字背后真正露出来的背景。"""
            from PySide6.QtGui import QImage, QPainterPath
            w, h = self.width(), self.height()
            img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
            img.fill(0)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setPen(QPen(QColor(255, 255, 255), 12.0))   # 连描边带抗锯齿一起盖住
            p.setBrush(QColor(255, 255, 255))
            now = datetime.datetime.now()
            tm, dt = self._texts(now)
            pad_y = self._pad_y
            rows = [(tm, self.f_time, pad_y, self.h_time)]
            if self.cfg["show_date"]:
                rows.append((dt, self.f_date,
                             pad_y + self.h_time + self.gap, self.h_date))
            for text, font, top, height in rows:
                fm = QFontMetrics(font)
                x0 = self._line_x(fm.horizontalAdvance(text))
                y = top + (height - fm.height()) / 2.0 + fm.ascent()
                path = QPainterPath()
                path.addText(x0, y, font, text)
                p.drawPath(path)
            p.end()
            raw = bytes(img.constBits())
            mask = bytearray(w * h)
            for i in range(w * h):
                j = i * 4
                if raw[j] or raw[j + 1] or raw[j + 2]:
                    mask[i] = 1
            return mask

        def _stats_of(self, pts):
            """采样点 → 判定统计：综合分、明暗占比、分位、纹理密度、主色相。"""
            n = len(pts)
            if n < 12:
                return None
            mean_l = 0.0
            mean_v = 0.0
            dark = 0
            bright = 0
            for p in pts:
                L = p[2]
                mean_l += L
                mean_v += p[4]
                if L < 35.0:
                    dark += 1
                elif L > 70.0:
                    bright += 1
            mean_l /= n
            mean_v = mean_v / n / 255.0 * 100.0
            order = sorted(pts, key=lambda q: q[2])
            s03 = order[int((n - 1) * 0.03)]
            s10 = order[int((n - 1) * 0.10)]
            s90 = order[int((n - 1) * 0.90)]
            s97 = order[int((n - 1) * 0.97)]
            # 纹理密度：同一行相邻采样点的 L* 差均值，细节越多越大
            dsum = 0.0
            dcnt = 0
            last = {}
            for p in pts:
                ly = last.get(p[1])
                if ly is not None:
                    dx = p[0] - ly[0]
                    if 0 < dx <= 4:
                        dsum += abs(p[2] - ly[1])
                        dcnt += 1
                last[p[1]] = (p[0], p[2])
            tex = dsum / dcnt if dcnt else 0.0
            # 主色相：彩色像素够多才算（圆周平均，避免红紫边界跳变）
            hs = 0.0
            hc = 0.0
            cn = 0
            for p in pts:
                r, g, b = p[5], p[6], p[7]
                mx = max(r, g, b)
                mn = min(r, g, b)
                if mx - mn >= 40 and mx >= 50:
                    if mx == r:
                        hu = (60.0 * ((g - b) / float(mx - mn)) + 360.0) % 360.0
                    elif mx == g:
                        hu = 60.0 * ((b - r) / float(mx - mn)) + 120.0
                    else:
                        hu = 60.0 * ((r - g) / float(mx - mn)) + 240.0
                    rad = hu * 0.017453292519943295
                    hs += math.cos(rad)
                    hc += math.sin(rad)
                    cn += 1
            hue = None
            if cn >= n * 0.35 and cn >= 8:
                hue = math.degrees(math.atan2(hc, hs)) % 360.0
            return {
                "light": win32gui.lightness_score(mean_l, mean_v),
                "dark": dark / float(n),
                "bright": bright / float(n),
                "spread": s90[2] - s10[2],
                "y_lo": s03[3],
                "y_hi": s97[3],
                "tex": tex,
                "hue": hue,
                "n": n,
            }

        def _judge_cell(self, s, old, locked, collide):
            """给一行定字色和描边档位，全自动，没有底板。

            顺序是死的：先定黑白本色，再谈描边。
              1. 定本色（只看背景亮度/对比，不看纹理也不看描边）：
                 - 均匀背景 → 综合分 + 不对称滞后（变白快、回深慢）
                 - 双峰混合 → 对比度 × 面积挑更合适的一侧，1.12 防抖
                 - 动态锁定 → 连续变化大就锁住当前本色
              2. 本色定了，才用描边补对比：
                 - 纹理密度：4 / 8 / 16 → 1 / 2 / 3 档
                 - 最差对比度不足 4.5:1 才抬档：<4.5→1、<2.5→2、<1.8→3
                 - 撞别的窗口 → 至少 1 档
            """
            prev_theme = old.get("theme") if old else None
            prev_level = int(old.get("level") or 0) if old else 0
            prev_luma = old.get("luma") if old else None
            y_dark = _hex_luminance(self.cfg.get("fg_light", "#171B22"))
            y_white = _hex_luminance(self.cfg.get("fg", "#FFFFFF"))
            dirty = (s["dark"] >= 0.05 and s["bright"] >= 0.15
                     and s["spread"] >= 28.0)
            if dirty:
                face_white = _contrast_ratio(y_white, s["y_lo"])
                face_dark = _contrast_ratio(y_dark, s["y_hi"])
                # 面积大的那一峰更该被正面照顾，但对比度仍是主导
                score_white = face_white * (0.8 + 0.4 * min(1.0, s["dark"] * 2.0))
                score_dark = face_dark * (0.8 + 0.4 * min(1.0, s["bright"] * 2.0))
                want = "dark" if score_white >= score_dark else "light"
                if prev_theme and want != prev_theme:
                    a, b = ((score_white, score_dark) if want == "dark"
                            else (score_dark, score_white))
                    if a < b * 1.12:
                        want = prev_theme
            else:
                luma = s["light"]
                if prev_theme == "light":
                    want = "dark" if luma < 49.0 else "light"
                elif prev_theme == "dark":
                    want = "light" if luma > 63.0 else "dark"
                else:
                    want = "light" if luma >= 55.0 else "dark"
                if prev_luma is not None and abs(luma - prev_luma) < 4.0:
                    want = prev_theme or want
            if locked and prev_theme:
                want = prev_theme

            # ---- 本色已定，下面只算描边档位，描边不会反过来改本色
            y_text = y_dark if want == "light" else y_white
            worst = min(_contrast_ratio(y_text, s["y_lo"]),
                        _contrast_ratio(y_text, s["y_hi"]))
            level = 0
            tex = s["tex"]
            if tex >= 16.0:
                level = 3
            elif tex >= 8.0:
                level = 2
            elif tex >= 4.0:
                level = 1
            if worst < 1.8:
                level = max(level, 3)
            elif worst < 2.5:
                level = max(level, 2)
            elif worst < 4.5:
                level = max(level, 1)
            if collide:
                level = max(level, 1)
            # 档位回落慢一点，免得在临界值上抖
            if prev_level > 0 and level < prev_level - 1:
                level = prev_level - 1
            return {"theme": want, "level": int(level), "luma": s["light"],
                    "tex": tex, "hue": s.get("hue")}

        def _check_collide(self):
            """时钟压在别的应用窗口上（游戏 UI、播放器之类）就记一笔。"""
            try:
                fr = win32gui.foreground_window_rect()
                if not fr:
                    self._collide = False
                    return
                x, y = self.x(), self.y()
                w, h = self.width(), self.height()
                ox = max(0, min(x + w, fr[2]) - max(x, fr[0]))
                oy = max(0, min(y + h, fr[3]) - max(y, fr[1]))
                self._collide = (ox * oy) > (w * h * 0.15)
            except Exception:
                self._collide = False

        def _line_points(self, text, font, top, height, pts):
            """只取这一行字实际落笔范围（字宽 × 字高）里的背景点。

            窗口左右还留着 pad_x 的透明边，压到桌面亮缝上会把整行判反，
            所以不拿整个窗口矩形去采样。字形遮罩已经剔掉自己画的字，
            剩下的空隙就是字底真背景。
            """
            fm = QFontMetrics(font)
            tw = fm.horizontalAdvance(text)
            x0 = self._line_x(tw)
            x1 = x0 + tw
            y0 = top + (height - fm.height()) / 2.0
            y1 = y0 + fm.height()
            return [p for p in pts
                    if x0 - 2.0 <= p[0] <= x1 + 2.0
                    and y0 - 2.0 <= p[1] <= y1 + 2.0]

        def _judge_once(self, pts):
            """时间和日期合成一行判：要变白一起变白，要变深一起变深。"""
            s = self._stats_of(pts)
            if s is None:
                return
            # 动态场景：连续几帧变化大就锁色，免得在视频/动画上狂闪
            prev = self._line_last.get("time")
            if prev is not None:
                diff = (abs(s["light"] - prev["light"])
                        + 0.6 * abs(s["tex"] - prev["tex"]))
                if diff > 12.0:
                    self._line_dyn["time"] = min(5, self._line_dyn["time"] + 1)
                else:
                    self._line_dyn["time"] = max(0, self._line_dyn["time"] - 1)
            self._line_last["time"] = s
            locked = self._line_dyn["time"] >= 3
            old = self._line_cells.get("time")
            if isinstance(old, list):
                old = old[0] if old else None
            st = self._judge_cell(s, old, locked, self._collide)
            st["ch"] = "all"
            self._line_cells["time"] = st
            self._line_cells["date"] = st

        def _text_box(self, tm, dt):
            """时间+日期两行字形实际覆盖的紧凑包围盒（窗口内坐标）。"""
            from PySide6.QtCore import QRectF
            fm = QFontMetrics(self.f_time)
            tw = fm.horizontalAdvance(tm)
            x0 = self._line_x(tw)
            y0 = self._pad_y + (self.h_time - fm.height()) / 2.0
            box = QRectF(x0, y0, tw, fm.height())
            if self.cfg["show_date"]:
                fm2 = QFontMetrics(self.f_date)
                tw2 = fm2.horizontalAdvance(dt)
                x2 = self._line_x(tw2)
                y2 = (self._pad_y + self.h_time + self.gap
                      + (self.h_date - fm2.height()) / 2.0)
                box = box.united(QRectF(x2, y2, tw2, fm2.height()))
            sx = max(0, int(box.left()) - 1)
            sy = max(0, int(box.top()) - 1)
            ex = min(self.width(), int(box.right() + 1.99) + 1)
            ey = min(self.height(), int(box.bottom() + 1.99) + 1)
            if ex - sx < 8 or ey - sy < 8:
                return None
            return sx, sy, ex - sx, ey - sy

        def _sample_background(self):
            """全自动判定：抓窗口整块、用字形遮罩剔掉自己的字，整行给
            时间/日期定统一的字色和描边档位（没有底板）。"""
            if not self.cfg.get("auto_contrast"):
                self._line_cells = {"time": None, "date": None}
                return
            try:
                self._check_collide()
                x, y = self.x(), self.y()
                w, h = self.width(), self.height()
                now = datetime.datetime.now()
                tm, dt = self._texts(now)
                # 只采文字实际占的那一块，窗口内边距不算——不然时钟贴着
                # 深浅交界时，左边留白会把浅色算进来，把字判成深色
                box = self._text_box(tm, dt)
                if box is None:
                    return
                sx, sy, sw, sh = box
                mask = self._glyph_mask()
                sub = bytearray(sw * sh)
                for yy in range(sh):
                    src = (sy + yy) * w + sx
                    sub[yy * sw:(yy + 1) * sw] = mask[src:src + sw]
                pts = win32gui.grab_window(x + sx, y + sy, sw, sh, sub, step=2)
                if not pts:
                    return
                pts = [(p[0] + sx, p[1] + sy) + p[2:] for p in pts]
                pad_y = self._pad_y
                all_pts = self._line_points(tm, self.f_time, pad_y,
                                            self.h_time, pts)
                if self.cfg["show_date"]:
                    all_pts += self._line_points(
                        dt, self.f_date, pad_y + self.h_time + self.gap,
                        self.h_date, pts)
                self._judge_once(all_pts)
            except Exception as e:
                log("背景采样失败: %r" % (e,))

        def _line_x(self, text_w):
            """朝时钟靠的那一边对齐：贴右贴右内边距，贴左贴左内边距。"""
            pad = self._pad_x
            if self._edge_right():
                return float(self.width() - pad - text_w)
            return float(pad)

        def _draw_line(self, p, top, height, text, font, st, fallback_theme):
            """整行绘制：整行用同一个字色和描边档位。"""
            from PySide6.QtGui import QPainterPath
            fm = QFontMetrics(font)
            x0 = self._line_x(fm.horizontalAdvance(text))
            y = top + (height - fm.height()) / 2.0 + fm.ascent()
            theme = (st or {}).get("theme") or fallback_theme
            level = int((st or {}).get("level") or 0)
            color = self.cfg["fg_light"] if theme == "light" else self.cfg["fg"]
            path = QPainterPath()
            path.addText(x0, y, font, text)
            self._paint_glyphs(p, [(path, color, theme, level)])

        def _outline_params(self, level):
            """轮廓粗细与浓度只听用户滑块；自动判定只负责选黑白字色。

            以前这里会按 level 硬抬到 1.2/2.05/2.7，面板上填 1.0 也照样被
            顶到 2.7 甚至叠到 4px，等于滑块没用了。现在 level 不再参与。
            """
            sc = self._scale
            sa = int(self.cfg.get("shadow_alpha", 0) or 0)
            ow = float(self.cfg.get("outline_width", 0) or 0) * sc
            if self.cfg["style"] == "watermark" and ow <= 0:
                ow = 1.8 * sc
            return sa, ow

        def _paint_glyphs(self, p, glyphs):
            """先统一描边、再统一填字，避免后一个字的描边盖住前一个字。"""
            from PySide6.QtGui import QPainterPath
            for path, _color, theme, level in glyphs:
                sa, ow = self._outline_params(level)
                if sa <= 0:
                    continue
                if ow <= 0:
                    shadow = QPainterPath(path)
                    shadow.translate(0, 2)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(0, 0, 0, sa))
                    p.drawPath(shadow)
                    continue
                if theme == "light":
                    oc = QColor(255, 255, 255, max(1, int(sa * 0.55)))
                    oc2 = QColor(255, 255, 255, max(1, int(sa * 0.30)))
                    oc3 = QColor(255, 255, 255, max(1, int(sa * 0.14)))
                else:
                    oc = QColor(0, 0, 0, max(1, sa))
                    oc2 = QColor(0, 0, 0, max(1, int(sa * 0.42)))
                    oc3 = QColor(0, 0, 0, max(1, int(sa * 0.20)))
                p.setBrush(Qt.NoBrush)
                # 三层由外到内收窄，整体宽度都乘用户设的 ow，不再额外叠粗
                for pen, mult in ((oc3, 2.0), (oc2, 1.4), (oc, 1.0)):
                    p.setPen(QPen(pen, ow * mult))
                    p.drawPath(path)
            p.setPen(Qt.NoPen)
            for path, color, _theme, _level in glyphs:
                p.setBrush(QColor(color))
                p.drawPath(path)

        def paintEvent(self, ev):
            try:
                p = QPainter(self)
                p.setRenderHint(QPainter.Antialiasing, True)
                p.setRenderHint(QPainter.TextAntialiasing, True)

                now = datetime.datetime.now()
                tm, dt = self._texts(now)
                pad_y = self._pad_y
                radius = float(self.cfg["corner_radius"]) * self._scale

                bg_alpha = 0 if self.cfg["style"] == "watermark" else int(self.cfg["bg_alpha"])
                if bg_alpha > 0:
                    bg = QColor(self.cfg["bg"])
                    bg.setAlpha(bg_alpha)
                    p.setPen(QPen(QColor(255, 255, 255, 18), 1))
                    p.setBrush(bg)
                    p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1),
                                      radius, radius)

                self._draw_line(p, pad_y, self.h_time, tm, self.f_time,
                                self._line_cells.get("time"), "dark")
                if self.cfg["show_date"]:
                    self._draw_line(p, pad_y + self.h_time + self.gap,
                                    self.h_date, dt, self.f_date,
                                    self._line_cells.get("date"), "dark")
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
                screen = self._target_screen()
                if screen is not None:
                    geo = screen.availableGeometry()
                    key = (id(screen), int(self.cfg.get("screen", 0) or 0),
                           geo.width(), geo.height(), geo.x(), geo.y(), self._scale)
                    if self._last_geo != key:
                        self._last_geo = key
                        self._place()
                        self._line_cells = {"time": None, "date": None}
                        self._line_last = {"time": None, "date": None}
                        self._line_dyn = {"time": 0, "date": 0}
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
