"""
ScreenClock 设置面板（Win11 Fluent 风格）

窗口大小固定不可拖动缩放；界面缩放跟随目标屏幕：1080P 为 1.0，2K/4K 按逻辑宽度
同比放大（与时钟同一套 screen_scale），窗口尺寸、字号、间距、图标一并缩放；
打开时落在鼠标所在那块屏幕的中央，多屏也不会跑到别的显示器上。

拖动即时生效，直接改写 config.json，时钟会自己重新加载。
"""

import os
import sys
import json

from PySide6.QtCore import Qt, QTimer, QRectF, QSize
from PySide6.QtGui import (QColor, QPainter, QFont, QFontDatabase, QGuiApplication,
                           QCursor, QPen, QPainterPath, QRegion)
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QGroupBox,
    QComboBox, QSlider, QCheckBox, QPushButton, QLabel,
    QColorDialog, QScrollArea, QFrame, QGridLayout, QSizePolicy,
    QGraphicsDropShadowEffect, QListView
)

from app_config import CONFIG_PATH, DEFAULT_CONFIG, load_config, save_config
from app_clock import screen_class, screen_scale
import i18n


# Win11 浅色 Fluent 风格样式表
APP_QSS = """
QWidget#root { background: transparent; color: #1A1A1A; }
QFrame#shell {
    background: #F3F3F3;
    border: 1px solid #DEDEDE;
    border-radius: 10px;
}
QWidget#titlebar { background: transparent; }
QWidget#content { background: transparent; }
QLabel#caption { color: #1A1A1A; font-size: 13px; font-weight: 600; }
QPushButton#caption_close {
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 0px;
    min-height: 0px;
    min-width: 0px;
    color: #1A1A1A;
    font-size: 14px;
}
QPushButton#caption_close:hover { background: #C42B1C; color: #FFFFFF; }
QPushButton#caption_close:pressed { background: #A3261A; color: #FFFFFF; }
QLabel { color: #1A1A1A; background: transparent; }
QLabel#title { font-size: 22px; font-weight: 600; }
QLabel#subtitle { color: #5D5D5D; font-size: 12px; }
QLabel#hint { color: #6E6E6E; font-size: 11px; }
QLabel#colhead { color: #6E6E6E; font-size: 11px; }
QLabel#val { color: #4D4D4D; font-size: 12px; }

QGroupBox {
    background: #FFFFFF;
    border: 1px solid #E5E5E5;
    border-radius: 8px;
    margin-top: 24px;
    padding: 0px;
    font-size: 13px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 4px;
    top: 3px;
    padding: 0 2px;
    color: #1A1A1A;
    font-weight: 600;
    font-size: 13px;
}

QComboBox {
    min-width: 130px;
    background: #FFFFFF;
    color: #1A1A1A;
    border: 1px solid #D3D3D3;
    border-bottom-color: #B6B6B6;
    border-radius: 5px;
    padding: 3px 26px 3px 9px;
    min-height: 22px;
}
QComboBox:hover { background: #FAFAFA; border-color: #C4C4C4; }
QComboBox:focus { border: 1px solid #0067C0; border-bottom: 2px solid #0067C0; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow { image: none; width: 0px; height: 0px; }
QComboBox QAbstractItemView {
    background: #FFFFFF;
    color: #1A1A1A;
    border: 1px solid #E1E1E1;
    border-radius: 8px;
    outline: 0;
    padding: 4px;
    selection-background-color: transparent;
    selection-color: #1A1A1A;
}
QComboBox QAbstractItemView::item {
    min-height: 28px;
    padding: 0px 10px;
    border-radius: 4px;
    color: #1A1A1A;
}
QComboBox QAbstractItemView::item:hover { background: #F0F0F0; }
QComboBox QAbstractItemView::item:selected { background: #EAEAEA; }

QPushButton {
    background: #FFFFFF;
    color: #1A1A1A;
    border: 1px solid #D3D3D3;
    border-bottom-color: #B6B6B6;
    border-radius: 6px;
    padding: 6px 20px;
    min-height: 20px;
    font-size: 13px;
}
QPushButton:hover { background: #F7F7F7; border-color: #C4C4C4; }
QPushButton:pressed { background: #EFEFEF; }
QPushButton#primary {
    background: #0067C0;
    color: #FFFFFF;
    border: 1px solid #0067C0;
    border-bottom-color: #005AA7;
    font-weight: 600;
}
QPushButton#primary:hover { background: #1975C5; border-color: #1975C5; }
QPushButton#primary:pressed { background: #005AA7; }

QSlider { min-height: 22px; }
QSlider::groove:horizontal {
    height: 4px; background: #D9D9D9; border-radius: 2px;
}
QSlider::sub-page:horizontal { background: #0067C0; border-radius: 2px; }
QSlider::add-page:horizontal { background: #D9D9D9; border-radius: 2px; }
QSlider::handle:horizontal {
    width: 12px; height: 12px; margin: -4px 0;
    border-radius: 6px; background: #0067C0; border: none;
}
QSlider::handle:horizontal:hover { background: #1975C5; }
QSlider::handle:horizontal:pressed { background: #005AA7; }

QScrollArea { background: transparent; border: none; }
QScrollBar:vertical {
    background: transparent; width: 10px; margin: 2px 0 2px 0;
}
QScrollBar::handle:vertical {
    background: #C2C2C2; border-radius: 4px; min-height: 28px; margin: 0 2px;
}
QScrollBar::handle:vertical:hover { background: #A6A6A6; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
"""


# 设置面板的界面缩放：1080P@100% = 1.0，2K/4K 按逻辑宽度放大（与时钟同一套 screen_scale）
_UI_SCALE = 1.0


def _s(v):
    """按当前界面缩放取整像素值。"""
    return max(1, int(round(float(v) * _UI_SCALE)))


def _scale_qss(qss, sc):
    """把样式表里所有 Npx 按缩放系数重算，0 保持 0。"""
    import re

    def _rep(m):
        raw = float(m.group(1))
        if abs(raw) < 1e-6:
            return "0px"
        return "%dpx" % max(1, int(round(abs(raw) * sc))) if raw > 0 else "-%dpx" % max(1, int(round(abs(raw) * sc)))

    return re.sub(r"(-?\d+(?:\.\d+)?)px", _rep, qss)


def _ui_scale_for_cursor():
    """按鼠标所在屏幕算面板缩放；拿不到屏幕就 1.0。"""
    try:
        scr = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        return screen_scale(scr) if scr is not None else 1.0
    except Exception:
        return 1.0


class WinComboBox(QComboBox):
    """Win11 下拉框：自绘右侧小箭头，弹出列表是圆角白卡片 + 圆角悬停项。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        v = QListView(self)
        v.setMouseTracking(True)
        v.setSpacing(0)
        v.setUniformItemSizes(False)
        self.setView(v)
        self._fix_popup()

    def _fix_popup(self):
        win = self.view().window()
        win.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        win.setAttribute(Qt.WA_TranslucentBackground, True)
        win.setAutoFillBackground(False)
        # 去掉 Qt 弹层容器自带的方形灰框，只留下里面圆角白卡片
        try:
            win.setFrameShape(QFrame.NoFrame)
            win.setLineWidth(0)
            win.setStyleSheet(_scale_qss(
                "QComboBoxPrivateContainer { border: none; background: transparent; }",
                _UI_SCALE))
            v = self.view()
            v.setAttribute(Qt.WA_StyledBackground, True)
            v.setStyleSheet(_scale_qss(
                "QListView { background: #FFFFFF; border: 1px solid #E1E1E1;"
                " border-radius: 8px; padding: 4px; outline: 0; }", _UI_SCALE))
            v.viewport().setAutoFillBackground(False)
        except Exception:
            pass

    def showPopup(self):
        self._fix_popup()
        super().showPopup()
        try:
            win = self.view().window()
            win.setMask(QRegion(win.rect(), QRegion.RoundedRect, max(2, _s(8))))
        except Exception:
            pass

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor("#555555"), max(1.0, 1.4 * _UI_SCALE)))
        cx = self.width() - 14.0 * _UI_SCALE
        cy = self.height() / 2.0
        path = QPainterPath()
        path.moveTo(cx - 4.0 * _UI_SCALE, cy - 2.0 * _UI_SCALE)
        path.lineTo(cx, cy + 2.2 * _UI_SCALE)
        path.lineTo(cx + 4.0 * _UI_SCALE, cy - 2.0 * _UI_SCALE)
        p.drawPath(path)
        p.end()


class ToggleSwitch(QCheckBox):
    """Win11 风格开关：胶囊轨道加圆点，整行可点。"""

    W, H = 40, 22

    def __init__(self, text=""):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        # 开关尺寸跟着面板缩放走
        self.W = _s(40)
        self.H = _s(22)

    def sizeHint(self):
        fm = self.fontMetrics()
        return QSize(self.W + _s(10) + fm.horizontalAdvance(self.text()),
                     max(self.H + _s(4), fm.height() + _s(2)))

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.W), float(self.H)
        y = (self.height() - h) / 2.0
        on = self.isChecked()
        if not self.isEnabled():
            track = QColor("#D2D2D2")
        elif on:
            track = QColor("#0067C0")
        else:
            track = QColor("#C6C6C6")
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, y, w, h), h / 2.0, h / 2.0)
        pad = max(2.0, 3.0 * _UI_SCALE)
        d = h - 2.0 * pad
        kx = (w - d - pad) if on else pad
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(kx, y + pad, d, d))
        fm = self.fontMetrics()
        ty = (self.height() + fm.ascent() - fm.descent()) / 2.0
        p.setPen(QColor("#1A1A1A") if self.isEnabled() else QColor("#9A9A9A"))
        p.drawText(int(w + _s(10)), int(ty), self.text())
        if self.hasFocus():
            p.setPen(QColor("#0067C0"))
            p.setBrush(Qt.NoBrush)
            tw = fm.horizontalAdvance(self.text())
            g = max(2.0, 2.0 * _UI_SCALE)
            p.drawRoundedRect(QRectF(-g, y - g, w + _s(12) + tw + g, h + 2.0 * g),
                              max(2, _s(8)), max(2, _s(8)))
        p.end()


class ColorButton(QPushButton):
    def __init__(self, color, on_change, lang="zh"):
        super().__init__()
        self._color = color
        self._lang = lang
        self._on_change = on_change
        self.setFixedSize(_s(88), _s(28))
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._pick)
        self._repaint()

    def _repaint(self):
        c = QColor(self._color)
        lum = (c.red() * 299 + c.green() * 587 + c.blue() * 114) // 1000
        fg = "#111111" if lum > 150 else "#F5F5F5"
        raw = (
            "QPushButton{background:%s;color:%s;border:1px solid #D0D0D0;"
            "border-bottom:2px solid #B6B6B6;border-radius:6px;font-size:11px;"
            "font-weight:600;padding:1px 4px;min-height:0px;}"
            "QPushButton:hover{border-color:#9E9E9E;}"
            "QPushButton:pressed{background:%s;}" % (self._color, fg, self._color))
        self.setStyleSheet(_scale_qss(raw, _UI_SCALE))
        self.setText(self._color.upper())

    def _pick(self):
        c = QColorDialog.getColor(
            QColor(self._color), self, i18n.t("pick_color", self._lang))
        if c.isValid():
            self._color = c.name()
            self._repaint()
            self._on_change(self._color)


class TitleBar(QWidget):
    """无边框窗口的自绘标题栏：按住拖动，右侧 Win11 风格关闭按钮。"""

    def __init__(self, win):
        super().__init__(win)
        self._win = win
        self._drag = None
        self.setObjectName("titlebar")
        self.setFixedHeight(_s(40))
        self.setCursor(Qt.ArrowCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self._win.frameGeometry().topLeft()
            e.accept()

    def mouseMoveEvent(self, e):
        if self._drag is not None and (e.buttons() & Qt.LeftButton):
            self._win.move(e.globalPosition().toPoint() - self._drag)
            e.accept()

    def mouseReleaseEvent(self, e):
        self._drag = None
        e.accept()


class Settings(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.lang = self.cfg.get("language") or i18n.detect_lang()
        self._tr = []                 # (控件, 文案 key)：切语言只换文字，不重建
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(120)
        self._save_timer.timeout.connect(self._write)

        global _UI_SCALE
        _UI_SCALE = _ui_scale_for_cursor()
        self._sc = _UI_SCALE

        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet(_scale_qss(APP_QSS, self._sc))
        self.setWindowTitle(i18n.t("settings_title", self.lang))
        # 无边框 + 自绘标题栏，和面板成一体；大小锁死不能拖拽缩放
        # 尺寸跟着屏幕分辨率缩放：1080P 是 480x708，2K/4K 按同比例放大
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setFixedSize(_s(480), _s(708))
        self._build_ui()
        self._load_into_ui()
        self._retranslate()

    def center_on_cursor_screen(self):
        """落在鼠标当前那块屏幕中央（2K/4K 多屏也不会跑偏）。"""
        scr = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if scr is None:
            return
        geo = scr.availableGeometry()
        x = geo.x() + max(0, (geo.width() - self.width()) // 2)
        y = geo.y() + max(0, (geo.height() - self.height()) // 2)
        self.move(int(x), int(y))

    # ------------------------------------------------------------ 界面
    def _lb(self, key, obj=None):
        w = QLabel(i18n.t(key, self.lang))
        if obj:
            w.setObjectName(obj)
        self._tr.append((w, key))
        return w

    def _gb(self, key):
        w = QGroupBox(i18n.t(key, self.lang))
        self._tr.append((w, key))
        return w

    def _ck(self, key):
        w = ToggleSwitch(i18n.t(key, self.lang))
        self._tr.append((w, key))
        return w

    def _pb(self, key):
        w = QPushButton(i18n.t(key, self.lang))
        self._tr.append((w, key))
        return w

    def _form(self, box):
        f = QFormLayout(box)
        f.setContentsMargins(_s(14), _s(12), _s(14), _s(10))
        f.setHorizontalSpacing(_s(14))
        f.setVerticalSpacing(_s(8))
        f.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        f.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        return f

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(_s(12), _s(12), _s(12), _s(12))
        outer.setSpacing(0)

        shell = QFrame()
        shell.setObjectName("shell")
        shadow = QGraphicsDropShadowEffect(shell)
        shadow.setBlurRadius(24.0 * self._sc)
        shadow.setOffset(0, _s(4))
        shadow.setColor(QColor(0, 0, 0, 60))
        shell.setGraphicsEffect(shadow)
        outer.addWidget(shell)

        sl = QVBoxLayout(shell)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)

        # --- 自绘标题栏（和面板同底色，不再有系统白条和默认图标）
        self.titlebar = TitleBar(self)
        tb = QHBoxLayout(self.titlebar)
        tb.setContentsMargins(_s(18), 0, _s(8), 0)
        tb.setSpacing(_s(6))
        self.lb_title = self._lb("settings_title", "caption")
        tb.addWidget(self.lb_title)
        tb.addStretch(1)
        self.btn_close = QPushButton("✕")
        self.btn_close.setObjectName("caption_close")
        self.btn_close.setFixedSize(_s(36), _s(30))
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setFlat(True)
        self.btn_close.setFocusPolicy(Qt.NoFocus)
        self.btn_close.clicked.connect(self.close)
        tb.addWidget(self.btn_close)
        sl.addWidget(self.titlebar)

        content = QWidget()
        content.setObjectName("content")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(_s(18), 0, _s(18), _s(14))
        cl.setSpacing(_s(10))
        sl.addWidget(content, 1)

        sub = self._lb("settings_tip", "subtitle")
        sub.setWordWrap(True)
        cl.addWidget(sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, _s(4), 0)
        v.setSpacing(_s(6))

        # --- 语言（放最上面，改完立刻换文字）
        gl = self._gb("grp_language")
        fl = self._form(gl)
        self.cb_lang = WinComboBox()
        self.cb_lang.addItem("", "")
        for _code in i18n.SUPPORTED:
            self.cb_lang.addItem("", _code)
        self.cb_lang.currentIndexChanged.connect(self._language_changed)
        fl.addRow(self._lb("lbl_language"), self.cb_lang)
        v.addWidget(gl)

        # --- 位置
        g1 = self._gb("grp_position")
        f1 = self._form(g1)
        self.cb_screen = WinComboBox()
        self.cb_screen.currentIndexChanged.connect(self._screen_changed)
        f1.addRow(self._lb("lbl_screen"), self.cb_screen)
        self.lb_screen_info = QLabel()
        self.lb_screen_info.setObjectName("hint")
        self.lb_screen_info.setWordWrap(True)
        f1.addRow("", self.lb_screen_info)
        self._fill_screens()

        self.cb_pos = WinComboBox()
        for _pos in ("bottom-right", "bottom-left", "top-right", "top-left"):
            self.cb_pos.addItem("", _pos)
        self.cb_pos.currentIndexChanged.connect(self._changed)
        f1.addRow(self._lb("lbl_corner"), self.cb_pos)

        self.sl_mx = self._slider(0, 400)
        self.lb_mx = QLabel()
        self.lb_mx.setObjectName("val")
        self.sl_mx.valueChanged.connect(
            lambda v: self._slide("margin_x", v, 1.0, self.lb_mx, "px"))
        f1.addRow(self._lb("lbl_margin_x"), self._with_value(self.sl_mx, self.lb_mx))

        self.sl_my = self._slider(0, 400)
        self.lb_my = QLabel()
        self.lb_my.setObjectName("val")
        self.sl_my.valueChanged.connect(
            lambda v: self._slide("margin_y", v, 1.0, self.lb_my, "px"))
        f1.addRow(self._lb("lbl_margin_y"), self._with_value(self.sl_my, self.lb_my))
        v.addWidget(g1)

        # --- 大小与显示
        g2 = self._gb("grp_size")
        v2 = QVBoxLayout(g2)
        v2.setContentsMargins(_s(14), _s(12), _s(14), _s(10))
        v2.setSpacing(_s(8))
        f2 = QFormLayout()
        f2.setContentsMargins(0, 0, 0, 0)
        f2.setHorizontalSpacing(_s(14))
        f2.setVerticalSpacing(_s(8))
        f2.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        f2.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        v2.addLayout(f2)
        self.sl_tsize = self._slider(16, 90)
        self.lb_tsize = QLabel()
        self.lb_tsize.setObjectName("val")
        self.sl_tsize.valueChanged.connect(
            lambda v: self._slide("time_size", v, 1.0, self.lb_tsize, "px"))
        f2.addRow(self._lb("lbl_time_size"), self._with_value(self.sl_tsize, self.lb_tsize))

        self.sl_dsize = self._slider(8, 32)
        self.lb_dsize = QLabel()
        self.lb_dsize.setObjectName("val")
        self.sl_dsize.valueChanged.connect(
            lambda v: self._slide("date_size", v, 1.0, self.lb_dsize, "px"))
        f2.addRow(self._lb("lbl_date_size"), self._with_value(self.sl_dsize, self.lb_dsize))

        self.cb_tw = WinComboBox()
        self.cb_dw = WinComboBox()
        for _w in ("thin", "light", "regular", "medium", "bold", "black"):
            self.cb_tw.addItem(i18n.t("weight_" + _w, self.lang), _w)
            self.cb_dw.addItem(i18n.t("weight_" + _w, self.lang), _w)
        for cb in (self.cb_tw, self.cb_dw):
            cb.setCursor(Qt.PointingHandCursor)
        self.cb_tw.currentIndexChanged.connect(self._changed)
        self.cb_dw.currentIndexChanged.connect(self._changed)
        f2.addRow(self._lb("lbl_time_weight"), self.cb_tw)
        f2.addRow(self._lb("lbl_date_weight"), self.cb_dw)

        self.ck_sec = self._ck("chk_seconds")
        self.ck_date = self._ck("chk_date")
        self.ck_12 = self._ck("chk_12h")
        self.ck_hidden = self._ck("chk_hidden")
        for w in (self.ck_sec, self.ck_date, self.ck_12, self.ck_hidden):
            v2.addWidget(w)
            w.stateChanged.connect(self._changed)
        v.addWidget(g2)

        # --- 配色
        g3 = self._gb("grp_color")
        v3 = QVBoxLayout(g3)
        v3.setContentsMargins(_s(14), _s(12), _s(14), _s(10))
        v3.setSpacing(_s(8))
        self.ck_auto = self._ck("chk_auto_contrast")
        self.ck_auto.stateChanged.connect(self._changed)
        v3.addWidget(self.ck_auto)
        f3 = QFormLayout()
        f3.setContentsMargins(0, 0, 0, 0)
        f3.setHorizontalSpacing(_s(14))
        f3.setVerticalSpacing(_s(8))
        f3.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        f3.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        v3.addLayout(f3)

        self.c_fg = ColorButton(self.cfg["fg"], lambda c: self._set("fg", c), self.lang)
        self.c_sub = ColorButton(self.cfg["sub_fg"], lambda c: self._set("sub_fg", c), self.lang)
        self.c_fgl = ColorButton(self.cfg["fg_light"], lambda c: self._set("fg_light", c), self.lang)
        self.c_subl = ColorButton(self.cfg["sub_fg_light"], lambda c: self._set("sub_fg_light", c), self.lang)

        grid = QGridLayout()
        grid.setHorizontalSpacing(_s(10))
        grid.setVerticalSpacing(_s(8))
        head1 = self._lb("head_time", "colhead")
        head2 = self._lb("head_date", "colhead")
        for lb in (head1, head2):
            lb.setAlignment(Qt.AlignCenter)
        grid.addWidget(head1, 0, 1)
        grid.addWidget(head2, 0, 2)
        grid.addWidget(self._lb("bg_dark"), 1, 0)
        grid.addWidget(self.c_fg, 1, 1)
        grid.addWidget(self.c_sub, 1, 2)
        grid.addWidget(self._lb("bg_light"), 2, 0)
        grid.addWidget(self.c_fgl, 2, 1)
        grid.addWidget(self.c_subl, 2, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        f3.addRow("", grid)
        v.addWidget(g3)

        # --- 透明度
        g4 = self._gb("grp_opacity")
        f4 = self._form(g4)
        self.sl_op = self._slider(20, 100)
        self.lb_op = QLabel()
        self.lb_op.setObjectName("val")
        self.sl_op.valueChanged.connect(lambda v: self._slide("opacity", v, 100.0, self.lb_op))
        f4.addRow(self._lb("lbl_opacity"), self._with_value(self.sl_op, self.lb_op))

        self.sl_bg = self._slider(0, 255)
        self.lb_bg = QLabel()
        self.lb_bg.setObjectName("val")
        self.sl_bg.valueChanged.connect(lambda v: self._slide("bg_alpha", v, 1.0, self.lb_bg))
        f4.addRow(self._lb("lbl_bg_alpha"), self._with_value(self.sl_bg, self.lb_bg))

        self.sl_sh = self._slider(0, 255)
        self.lb_sh = QLabel()
        self.lb_sh.setObjectName("val")
        self.sl_sh.valueChanged.connect(lambda v: self._slide("shadow_alpha", v, 1.0, self.lb_sh))
        f4.addRow(self._lb("lbl_shadow"), self._with_value(self.sl_sh, self.lb_sh))

        self.sl_ow = self._slider(20, 300)
        self.lb_ow = QLabel()
        self.lb_ow.setObjectName("val")
        self.sl_ow.valueChanged.connect(
            lambda v: self._slide_float("outline_width", v / 100.0, self.lb_ow))
        f4.addRow(self._lb("lbl_outline_w"), self._with_value(self.sl_ow, self.lb_ow))

        hint = self._lb("opacity_hint", "hint")
        hint.setWordWrap(True)
        f4.addRow("", hint)
        v.addWidget(g4)

        v.addStretch(1)
        scroll.setWidget(body)
        cl.addWidget(scroll, 1)

        # --- 底部按钮
        btns = QHBoxLayout()
        btns.setSpacing(_s(10))
        b_reset = self._pb("btn_reset")
        b_reset.setCursor(Qt.PointingHandCursor)
        b_reset.clicked.connect(self._reset)
        b_close = self._pb("btn_close")
        b_close.setObjectName("primary")
        b_close.setCursor(Qt.PointingHandCursor)
        b_close.clicked.connect(self.close)
        b_close.setDefault(True)
        btns.addWidget(b_reset)
        btns.addStretch(1)
        btns.addWidget(b_close)
        cl.addLayout(btns)

    def _slider(self, lo, hi):
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setSingleStep(1)
        s.setCursor(Qt.PointingHandCursor)
        return s

    def _with_value(self, slider, label):
        w = QWidget()
        w.setStyleSheet("background: transparent;")
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(_s(8))
        h.addWidget(slider, 1)
        label.setFixedWidth(_s(56))
        label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(label)
        return w

    # ------------------------------------------------------------ 屏幕
    def _fill_screens(self):
        """列出当前所有屏幕：屏幕 N · 物理分辨率 类别。"""
        try:
            screens = QGuiApplication.screens()
        except Exception:
            screens = []
        cur = self.cb_screen.currentData()
        self.cb_screen.blockSignals(True)
        self.cb_screen.clear()
        for i, scr in enumerate(screens):
            self.cb_screen.addItem(self._screen_label(i, scr), i)
        self.cb_screen.blockSignals(False)
        if cur is not None:
            j = self.cb_screen.findData(int(cur))
            if j >= 0:
                self.cb_screen.setCurrentIndex(j)

    def _screen_label(self, idx, screen):
        prefix = i18n.t("screen_prefix", self.lang) % (idx + 1)
        try:
            dpr = screen.devicePixelRatio() or 1.0
            w = int(round(screen.size().width() * dpr))
            h = int(round(screen.size().height() * dpr))
            return "%s · %d×%d %s" % (prefix, w, h, screen_class(screen))
        except Exception:
            return prefix

    def _current_screen(self):
        try:
            screens = QGuiApplication.screens()
        except Exception:
            return None
        idx = self.cb_screen.currentData()
        if idx is None:
            idx = 0
        try:
            return screens[int(idx)]
        except Exception:
            return screens[0] if screens else None

    def _screen_changed(self, *_):
        self._update_screen_info()
        self._changed()

    def _update_screen_info(self):
        scr = self._current_screen()
        if scr is None:
            self.lb_screen_info.setText("")
            return
        cls = screen_class(scr)
        sc = screen_scale(scr)
        self.lb_screen_info.setText(
            i18n.t("screen_info", self.lang) % (cls, "%.2f" % sc))

    # ------------------------------------------------------------ 数据
    def _load_into_ui(self):
        c = self.cfg
        li = self.cb_lang.findData(c.get("language", "") or "")
        self.cb_lang.setCurrentIndex(max(0, li))
        si = self.cb_screen.findData(int(c.get("screen", 0) or 0))
        self.cb_screen.blockSignals(True)
        self.cb_screen.setCurrentIndex(max(0, si))
        self.cb_screen.blockSignals(False)
        self._update_screen_info()
        idx = self.cb_pos.findData(c["position"])
        self.cb_pos.setCurrentIndex(max(0, idx))
        self.sl_mx.setValue(int(c["margin_x"]))
        self.sl_my.setValue(int(c["margin_y"]))
        self.sl_tsize.setValue(int(c["time_size"]))
        self.sl_dsize.setValue(int(c["date_size"]))
        self.lb_mx.setText("%dpx" % int(c["margin_x"]))
        self.lb_my.setText("%dpx" % int(c["margin_y"]))
        self.lb_tsize.setText("%dpx" % int(c["time_size"]))
        self.lb_dsize.setText("%dpx" % int(c["date_size"]))
        self.cb_tw.setCurrentIndex(max(0, self.cb_tw.findData(c.get("time_weight", "bold"))))
        self.cb_dw.setCurrentIndex(max(0, self.cb_dw.findData(c.get("date_weight", "regular"))))
        self.ck_sec.setChecked(bool(c["show_seconds"]))
        self.ck_date.setChecked(bool(c["show_date"]))
        self.ck_12.setChecked(bool(c["hour12"]))
        self.ck_hidden.setChecked(bool(c.get("hidden", False)))
        self.ck_auto.setChecked(bool(c.get("auto_contrast", True)))
        self.sl_op.setValue(int(round(float(c["opacity"]) * 100)))
        self.sl_bg.setValue(int(c["bg_alpha"]))
        self.sl_sh.setValue(int(c["shadow_alpha"]))
        self.sl_ow.setValue(int(round(float(c.get("outline_width", 0.9)) * 100)))
        self.lb_op.setText("%d%%" % self.sl_op.value())
        self.lb_bg.setText(str(self.sl_bg.value()))
        self.lb_sh.setText(str(self.sl_sh.value()))
        self.lb_ow.setText("%.1f" % (self.sl_ow.value() / 100.0))

    def _collect(self):
        c = self.cfg
        sd = self.cb_screen.currentData()
        c["screen"] = int(sd) if sd is not None else 0
        c["position"] = self.cb_pos.currentData()
        c["margin_x"] = int(self.sl_mx.value())
        c["margin_y"] = int(self.sl_my.value())
        c["time_size"] = int(self.sl_tsize.value())
        c["date_size"] = int(self.sl_dsize.value())
        c["time_weight"] = self.cb_tw.currentData()
        c["date_weight"] = self.cb_dw.currentData()
        c["show_seconds"] = self.ck_sec.isChecked()
        c["show_date"] = self.ck_date.isChecked()
        c["hour12"] = self.ck_12.isChecked()
        c["hidden"] = self.ck_hidden.isChecked()
        c["auto_contrast"] = self.ck_auto.isChecked()
        c["opacity"] = self.sl_op.value() / 100.0
        c["bg_alpha"] = self.sl_bg.value()
        c["shadow_alpha"] = self.sl_sh.value()
        c["outline_width"] = self.sl_ow.value() / 100.0
        return c

    def _retranslate(self):
        """只换文字，不重建控件——重建会白屏，还会把旧控件留在窗口上。"""
        self.setWindowTitle(i18n.t("settings_title", self.lang))
        for w, key in self._tr:
            text = i18n.t(key, self.lang)
            if isinstance(w, QGroupBox):
                w.setTitle(text)
            else:
                w.setText(text)
                if isinstance(w, ToggleSwitch):
                    w.updateGeometry()
                    w.update()
        self._fill_screens()
        self._update_screen_info()
        for i in range(self.cb_lang.count()):
            data = self.cb_lang.itemData(i) or ""
            key = "lang_follow_system" if not data else "lang_" + data
            self.cb_lang.setItemText(i, i18n.t(key, self.lang))
        for i in range(self.cb_pos.count()):
            data = self.cb_pos.itemData(i)
            self.cb_pos.setItemText(i, i18n.t("pos_" + data, self.lang))
        for cb in (self.cb_tw, self.cb_dw):
            for i in range(cb.count()):
                cb.setItemText(i, i18n.t("weight_" + cb.itemData(i), self.lang))
        for c in (self.c_fg, self.c_sub, self.c_fgl, self.c_subl):
            c._lang = self.lang

    def _language_changed(self, *_):
        """切换语言：先存盘，再逐项换文字。"""
        chosen = self.cb_lang.currentData() or ""
        self.cfg["language"] = chosen
        self.lang = chosen or i18n.detect_lang()
        save_config(dict(self.cfg))
        self._retranslate()
        self._save_timer.stop()

    def _changed(self, *a):
        self._save_timer.start()

    def _slide_float(self, key, value, label):
        self.cfg[key] = round(value, 2)
        label.setText("%.1f" % value)
        self._save_timer.start()

    def _slide(self, key, value, div, label, unit=""):
        if key == "opacity":
            label.setText("%d%%" % value)
        elif unit:
            label.setText("%d%s" % (value, unit))
        else:
            label.setText(str(value))
        if key in ("margin_x", "margin_y", "time_size", "date_size"):
            self.cfg[key] = int(value)
        self._save_timer.start()

    def _set(self, key, value):
        self.cfg[key] = value
        self._save_timer.start()

    def _write(self):
        try:
            cfg = self._collect()
            save_config(cfg)
        except Exception as e:
            print("保存失败:", e)

    def _reset(self):
        keep_lang = self.cfg.get("language", "")
        keep_screen = self.cb_screen.currentData()
        self.cfg = dict(DEFAULT_CONFIG)
        self.cfg["language"] = keep_lang
        if keep_screen is not None:
            self.cfg["screen"] = int(keep_screen)
        self.c_fg._color = self.cfg["fg"]; self.c_fg._repaint()
        self.c_sub._color = self.cfg["sub_fg"]; self.c_sub._repaint()
        self.c_fgl._color = self.cfg["fg_light"]; self.c_fgl._repaint()
        self.c_subl._color = self.cfg["sub_fg_light"]; self.c_subl._repaint()
        self._load_into_ui()
        self._write()


def _ui_font_families():
    """Win11 优先 Segoe UI Variable，其次 Segoe UI，西文缺字走微软雅黑/游ゴシック。"""
    try:
        avail = set(QFontDatabase.families())
    except Exception:
        avail = set()
    fams = [fam for fam in ("Segoe UI Variable Text", "Segoe UI",
                            "Microsoft YaHei UI", "Yu Gothic UI",
                            "Microsoft YaHei") if fam in avail]
    return fams or ["Segoe UI"]


def run():
    # 2K / 4K 屏幕：跟随系统每屏 DPI 缩放，不做 125%/150% 的整数取整，
    # 避免高分屏下图标、圆角、文字发虚或整块偏大偏小。
    try:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass
    global _UI_SCALE
    app = QApplication(sys.argv)
    _UI_SCALE = _ui_scale_for_cursor()
    app.setStyle("Fusion")
    app.setStyleSheet(_scale_qss(APP_QSS, _UI_SCALE))
    f = QFont()
    try:
        f.setFamilies(_ui_font_families())
    except Exception:
        f = QFont(_ui_font_families()[0])
    f.setPixelSize(_s(13))
    app.setFont(f)
    w = Settings()
    w.center_on_cursor_screen()
    w.show()
    sys.exit(app.exec())
