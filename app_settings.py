"""
ScreenClock 设置面板
拖动即时生效，直接改写 config.json，时钟会自己重新加载。
"""

import os
import sys
import json

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QGroupBox,
    QComboBox, QSpinBox, QSlider, QCheckBox, QPushButton, QLabel,
    QColorDialog, QScrollArea, QFrame, QGridLayout
)

from app_config import CONFIG_PATH, DEFAULT_CONFIG, load_config, save_config
import i18n


class ColorButton(QPushButton):
    def __init__(self, color, on_change, lang="zh"):
        super().__init__()
        self._color = color
        self._lang = lang
        self._on_change = on_change
        self.setFixedSize(72, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._pick)
        self._repaint()

    def _repaint(self):
        c = QColor(self._color)
        lum = (c.red() * 299 + c.green() * 587 + c.blue() * 114) // 1000
        fg = "#111" if lum > 150 else "#eee"
        self.setStyleSheet(
            "QPushButton{background:%s;color:%s;border:1px solid #9AA0A8;"
            "border-radius:4px;font-size:11px;}" % (self._color, fg))
        self.setText(self._color.upper())

    def _pick(self):
        c = QColorDialog.getColor(
            QColor(self._color), self, i18n.t("pick_color", self._lang))
        if c.isValid():
            self._color = c.name()
            self._repaint()
            self._on_change(self._color)


class Settings(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.lang = self.cfg.get("language") or i18n.detect_lang()
        self._tr = []                 # (控件, 文案 key)：切语言只换文字，不重建
        self._sf = []                 # (微调框, 后缀 key)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(120)
        self._save_timer.timeout.connect(self._write)

        self.setWindowTitle(i18n.t("settings_title", self.lang))
        self.setMinimumWidth(440)
        self.resize(478, 770)
        self._build_ui()
        self._load_into_ui()

    # ------------------------------------------------------------ 界面
    def _lb(self, key):
        w = QLabel(i18n.t(key, self.lang))
        self._tr.append((w, key))
        return w

    def _gb(self, key):
        w = QGroupBox(i18n.t(key, self.lang))
        self._tr.append((w, key))
        return w

    def _ck(self, key):
        w = QCheckBox(i18n.t(key, self.lang))
        self._tr.append((w, key))
        return w

    def _pb(self, key):
        w = QPushButton(i18n.t(key, self.lang))
        self._tr.append((w, key))
        return w

    def _build_ui(self):
        T = lambda k: i18n.t(k, self.lang)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 12)
        outer.setSpacing(10)

        tip = self._lb("settings_tip")
        tip.setStyleSheet("color:#5A6068; font-size:12px;")
        outer.addWidget(tip)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(12)

        # --- 语言（放最上面，改完立刻换文字）
        gl = self._gb("grp_language")
        fl = QFormLayout(gl)
        fl.setLabelAlignment(Qt.AlignRight)
        self.cb_lang = QComboBox()
        self.cb_lang.addItem("", "")
        for _code in i18n.SUPPORTED:
            self.cb_lang.addItem("", _code)
        self.cb_lang.currentIndexChanged.connect(self._language_changed)
        fl.addRow(self._lb("lbl_language"), self.cb_lang)
        v.addWidget(gl)

        # --- 位置
        g1 = self._gb("grp_position")
        f1 = QFormLayout(g1)
        f1.setLabelAlignment(Qt.AlignRight)
        self.cb_pos = QComboBox()
        for _pos in ("bottom-right", "bottom-left", "top-right", "top-left"):
            self.cb_pos.addItem("", _pos)
        self.cb_pos.currentIndexChanged.connect(self._changed)
        f1.addRow(self._lb("lbl_corner"), self.cb_pos)

        self.sp_mx = self._spin(0, 400, "suffix_px_edge")
        self.sp_my = self._spin(0, 400, "suffix_px_edge")
        f1.addRow(self._lb("lbl_margin_x"), self.sp_mx)
        f1.addRow(self._lb("lbl_margin_y"), self.sp_my)
        v.addWidget(g1)

        # --- 大小与显示
        g2 = self._gb("grp_size")
        f2 = QFormLayout(g2)
        f2.setLabelAlignment(Qt.AlignRight)
        self.sp_tsize = self._spin(16, 90, "suffix_px")
        self.sp_dsize = self._spin(8, 32, "suffix_px")
        f2.addRow(self._lb("lbl_time_size"), self.sp_tsize)
        f2.addRow(self._lb("lbl_date_size"), self.sp_dsize)

        self.cb_tw = QComboBox()
        self.cb_dw = QComboBox()
        for _w in ("thin", "light", "regular", "medium", "bold", "black"):
            self.cb_tw.addItem(i18n.t("weight_" + _w, self.lang), _w)
            self.cb_dw.addItem(i18n.t("weight_" + _w, self.lang), _w)
        self.cb_tw.currentIndexChanged.connect(self._changed)
        self.cb_dw.currentIndexChanged.connect(self._changed)
        f2.addRow(self._lb("lbl_time_weight"), self.cb_tw)
        f2.addRow(self._lb("lbl_date_weight"), self.cb_dw)

        self.ck_sec = self._ck("chk_seconds")
        self.ck_date = self._ck("chk_date")
        self.ck_12 = self._ck("chk_12h")
        self.ck_hidden = self._ck("chk_hidden")
        row = QHBoxLayout()
        row.addWidget(self.ck_sec)
        row.addWidget(self.ck_date)
        row.addWidget(self.ck_12)
        row.addStretch(1)
        f2.addRow("", row)
        f2.addRow("", self.ck_hidden)
        for w in (self.ck_sec, self.ck_date, self.ck_12, self.ck_hidden):
            w.stateChanged.connect(self._changed)
        v.addWidget(g2)

        # --- 配色
        g3 = self._gb("grp_color")
        f3 = QFormLayout(g3)
        f3.setLabelAlignment(Qt.AlignRight)
        self.ck_auto = self._ck("chk_auto_contrast")
        self.ck_auto.stateChanged.connect(self._changed)
        f3.addRow("", self.ck_auto)

        self.cb_focus = QComboBox()
        for _m in ("auto", "multi", "center", "spot"):
            self.cb_focus.addItem(i18n.t("focus_" + _m, self.lang), _m)
        self.cb_focus.currentIndexChanged.connect(self._changed)
        f3.addRow(self._lb("lbl_focus_mode"), self.cb_focus)

        self.c_fg = ColorButton(self.cfg["fg"], lambda c: self._set("fg", c), self.lang)
        self.c_sub = ColorButton(self.cfg["sub_fg"], lambda c: self._set("sub_fg", c), self.lang)
        self.c_fgl = ColorButton(self.cfg["fg_light"], lambda c: self._set("fg_light", c), self.lang)
        self.c_subl = ColorButton(self.cfg["sub_fg_light"], lambda c: self._set("sub_fg_light", c), self.lang)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        head1 = self._lb("head_time")
        head2 = self._lb("head_date")
        for lb in (head1, head2):
            lb.setStyleSheet("color:#7A8189;font-size:11px;")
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
        f4 = QFormLayout(g4)
        f4.setLabelAlignment(Qt.AlignRight)
        self.sl_op = self._slider(20, 100)
        self.lb_op = QLabel()
        self.sl_op.valueChanged.connect(lambda v: self._slide("opacity", v, 100.0, self.lb_op))
        f4.addRow(self._lb("lbl_opacity"), self._with_value(self.sl_op, self.lb_op))

        self.sl_bg = self._slider(0, 255)
        self.lb_bg = QLabel()
        self.sl_bg.valueChanged.connect(lambda v: self._slide("bg_alpha", v, 1.0, self.lb_bg))
        f4.addRow(self._lb("lbl_bg_alpha"), self._with_value(self.sl_bg, self.lb_bg))

        self.sl_sh = self._slider(0, 255)
        self.lb_sh = QLabel()
        self.sl_sh.valueChanged.connect(lambda v: self._slide("shadow_alpha", v, 1.0, self.lb_sh))
        f4.addRow(self._lb("lbl_shadow"), self._with_value(self.sl_sh, self.lb_sh))

        self.sl_ow = self._slider(20, 300)
        self.lb_ow = QLabel()
        self.sl_ow.valueChanged.connect(
            lambda v: self._slide_float("outline_width", v / 100.0, self.lb_ow))
        f4.addRow(self._lb("lbl_outline_w"), self._with_value(self.sl_ow, self.lb_ow))

        hint = self._lb("opacity_hint")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#7A8189; font-size:11px;")
        f4.addRow("", hint)
        v.addWidget(g4)

        v.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # --- 底部按钮
        btns = QHBoxLayout()
        b_reset = self._pb("btn_reset")
        b_reset.clicked.connect(self._reset)
        b_close = self._pb("btn_close")
        b_close.clicked.connect(self.close)
        b_close.setDefault(True)
        btns.addWidget(b_reset)
        btns.addStretch(1)
        btns.addWidget(b_close)
        outer.addLayout(btns)

    def _spin(self, lo, hi, key=None):
        s = QSpinBox()
        s.setRange(lo, hi)
        if key:
            self._sf.append((s, key))
            s.setSuffix(i18n.t(key, self.lang))
        s.valueChanged.connect(self._changed)
        return s

    def _slider(self, lo, hi):
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setSingleStep(1)
        return s

    def _with_value(self, slider, label):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        h.addWidget(slider, 1)
        label.setFixedWidth(38)
        label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(label)
        return w

    # ------------------------------------------------------------ 数据
    def _load_into_ui(self):
        c = self.cfg
        li = self.cb_lang.findData(c.get("language", "") or "")
        self.cb_lang.setCurrentIndex(max(0, li))
        idx = self.cb_pos.findData(c["position"])
        self.cb_pos.setCurrentIndex(max(0, idx))
        self.sp_mx.setValue(int(c["margin_x"]))
        self.sp_my.setValue(int(c["margin_y"]))
        self.sp_tsize.setValue(int(c["time_size"]))
        self.sp_dsize.setValue(int(c["date_size"]))
        self.cb_tw.setCurrentIndex(max(0, self.cb_tw.findData(c.get("time_weight", "bold"))))
        self.cb_dw.setCurrentIndex(max(0, self.cb_dw.findData(c.get("date_weight", "regular"))))
        self.ck_sec.setChecked(bool(c["show_seconds"]))
        self.ck_date.setChecked(bool(c["show_date"]))
        self.ck_12.setChecked(bool(c["hour12"]))
        self.ck_hidden.setChecked(bool(c.get("hidden", False)))
        self.ck_auto.setChecked(bool(c.get("auto_contrast", True)))
        self.cb_focus.setCurrentIndex(max(0, self.cb_focus.findData(c.get("focus_mode", "auto"))))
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
        c["position"] = self.cb_pos.currentData()
        c["margin_x"] = self.sp_mx.value()
        c["margin_y"] = self.sp_my.value()
        c["time_size"] = self.sp_tsize.value()
        c["date_size"] = self.sp_dsize.value()
        c["time_weight"] = self.cb_tw.currentData()
        c["date_weight"] = self.cb_dw.currentData()
        c["show_seconds"] = self.ck_sec.isChecked()
        c["show_date"] = self.ck_date.isChecked()
        c["hour12"] = self.ck_12.isChecked()
        c["hidden"] = self.ck_hidden.isChecked()
        c["auto_contrast"] = self.ck_auto.isChecked()
        c["focus_mode"] = self.cb_focus.currentData()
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
        for w, key in self._sf:
            w.setSuffix(i18n.t(key, self.lang))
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
        for i in range(self.cb_focus.count()):
            self.cb_focus.setItemText(i, i18n.t("focus_" + self.cb_focus.itemData(i), self.lang))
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

    def _slide(self, key, value, div, label):
        if key == "opacity":
            label.setText("%d%%" % value)
        else:
            label.setText(str(value))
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
        self.cfg = dict(DEFAULT_CONFIG)
        self.cfg["language"] = keep_lang
        self.c_fg._color = self.cfg["fg"]; self.c_fg._repaint()
        self.c_sub._color = self.cfg["sub_fg"]; self.c_sub._repaint()
        self.c_fgl._color = self.cfg["fg_light"]; self.c_fgl._repaint()
        self.c_subl._color = self.cfg["sub_fg_light"]; self.c_subl._repaint()
        self._load_into_ui()
        self._write()


def run():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    w = Settings()
    w.show()
    sys.exit(app.exec())
