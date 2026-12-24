"""
屏幕时钟 · 多语言

语言代码：zh（简体中文）/ ja（日语）/ en（英语）
优先级：config.json 里的 language > Windows 系统首选 UI 语言 > zh
三语字典集中在这里，界面代码只管调 t()。
"""

import os
import json
import ctypes

SUPPORTED = ("en", "zh", "ja")
DEFAULT = "zh"

# Windows 系统 UI 语言 LCID → 我们的语言代码
_LCID_MAP = {
    0x0409: "en",  # English (US)
    0x0809: "en",  # English (UK)
    0x0407: "en",  # German —— 没有德语，退回英语
    0x040C: "en",  # French —— 同上
    0x0411: "ja",  # Japanese
    0x0804: "zh",  # Chinese (Simplified)
    0x0404: "zh",  # Chinese (Traditional) —— 简体顶上
    0x0C04: "zh",
    0x1004: "zh",
}


STRINGS = {
    # ---------- 卸载程序 ----------
    "uninstall_title": {
        "zh": "卸载屏幕时钟",
        "ja": "スクリーンクロックをアンインストール",
        "en": "Uninstall Screen Clock",
    },
    "uninstall_confirm": {
        "zh": "确定要卸载屏幕时钟吗？\n\n会删除程序、快捷方式、开机自启、\n证书和全部设置。",
        "ja": "スクリーンクロックをアンインストールしますか？\n\nプログラム、ショートカット、自動起動、\n証明書、すべての設定が削除されます。",
        "en": "Uninstall Screen Clock?\n\nThis removes the program, shortcuts, startup entry,\ncertificates, and all your settings.",
    },

    # ---------- 通用 ----------
    "app_title": {
        "zh": "屏幕时钟",
        "ja": "スクリーンクロック",
        "en": "Screen Clock",
    },

    # ---------- 设置面板 ----------
    "settings_title": {
        "zh": "屏幕时钟 · 设置",
        "ja": "スクリーンクロック · 設定",
        "en": "Screen Clock · Settings",
    },
    "settings_tip": {
        "zh": "改哪里，屏幕上的时钟立刻跟着变。",
        "ja": "変更すると、画面の時計にすぐ反映されます。",
        "en": "Changes apply to the on-screen clock instantly.",
    },
    "grp_position": {
        "zh": "位置", "ja": "位置", "en": "Position",
    },
    "pos_bottom-right": {
        "zh": "右下角", "ja": "右下", "en": "Bottom right",
    },
    "pos_bottom-left": {
        "zh": "左下角", "ja": "左下", "en": "Bottom left",
    },
    "pos_top-right": {
        "zh": "右上角", "ja": "右上", "en": "Top right",
    },
    "pos_top-left": {
        "zh": "左上角", "ja": "左上", "en": "Top left",
    },
    "lbl_corner": {
        "zh": "靠哪个角", "ja": "角の位置", "en": "Corner",
    },
    "lbl_margin_x": {
        "zh": "左右留白", "ja": "左右の余白", "en": "Horizontal margin",
    },
    "lbl_margin_y": {
        "zh": "上下留白", "ja": "上下の余白", "en": "Vertical margin",
    },
    "suffix_px_edge": {
        "zh": " 像素离屏幕边缘", "ja": " px 画面端から", "en": " px from edge",
    },
    "grp_size": {
        "zh": "大小与内容", "ja": "サイズと表示内容", "en": "Size & content",
    },
    "lbl_time_size": {
        "zh": "时间字号", "ja": "時刻のサイズ", "en": "Time size",
    },
    "lbl_date_size": {
        "zh": "日期字号", "ja": "日付のサイズ", "en": "Date size",
    },
    "lbl_time_weight": {
        "zh": "时间字重", "ja": "時刻の太さ", "en": "Time weight",
    },
    "lbl_date_weight": {
        "zh": "日期字重", "ja": "日付の太さ", "en": "Date weight",
    },
    "weight_thin": {"zh": "极细", "ja": "極細", "en": "Thin"},
    "weight_light": {"zh": "细体", "ja": "ライト", "en": "Light"},
    "weight_regular": {"zh": "常规", "ja": "標準", "en": "Regular"},
    "weight_medium": {"zh": "中等", "ja": "ミディアム", "en": "Medium"},
    "weight_bold": {"zh": "粗体", "ja": "ボールド", "en": "Bold"},
    "weight_black": {"zh": "特粗", "ja": "ブラック", "en": "Black"},
    "suffix_px": {
        "zh": " px", "ja": " px", "en": " px",
    },
    "chk_seconds": {
        "zh": "显示秒", "ja": "秒を表示", "en": "Show seconds",
    },
    "chk_date": {
        "zh": "显示日期", "ja": "日付を表示", "en": "Show date",
    },
    "chk_12h": {
        "zh": "12 小时制", "ja": "12 時間表示", "en": "12-hour clock",
    },
    "chk_hidden": {
        "zh": "暂时隐藏（进程还在，取消勾选就回来）",
        "ja": "一時的に隠す（プロセスは残り、解除で戻る）",
        "en": "Hide for now (keeps running, uncheck to restore)",
    },
    "grp_color": {
        "zh": "配色", "ja": "配色", "en": "Colors",
    },
    "chk_auto_contrast": {
        "zh": "根据背景自动切换（浅底用深字，深底用白字）",
        "ja": "背景に合わせて自動切替（明るい背景は濃字、暗い背景は白字）",
        "en": "Auto contrast (dark text on light, white text on dark)",
    },
    "lbl_focus_mode": {
        "zh": "对焦模式", "ja": "フォーカスモード", "en": "Focus mode",
    },
    "focus_auto": {
        "zh": "自动（多点 + 复杂背景保护）",
        "ja": "オート（多点＋複雑な背景の保護）",
        "en": "Auto (multi-point + complex-background guard)",
    },
    "focus_multi": {
        "zh": "多点", "ja": "多点", "en": "Multi-point",
    },
    "focus_center": {
        "zh": "中央重点", "ja": "中央重点", "en": "Center-weighted",
    },
    "focus_spot": {
        "zh": "单点", "ja": "スポット", "en": "Spot",
    },
    "head_time": {
        "zh": "时间", "ja": "時刻", "en": "Time",
    },
    "head_date": {
        "zh": "日期", "ja": "日付", "en": "Date",
    },
    "bg_dark": {
        "zh": "深色背景", "ja": "暗い背景", "en": "Dark background",
    },
    "bg_light": {
        "zh": "浅色背景", "ja": "明るい背景", "en": "Light background",
    },
    "pick_color": {
        "zh": "选择颜色", "ja": "色を選択", "en": "Choose color",
    },
    "grp_opacity": {
        "zh": "透明度", "ja": "透明度", "en": "Opacity",
    },
    "lbl_opacity": {
        "zh": "整体不透明度", "ja": "全体の不透明度", "en": "Overall opacity",
    },
    "lbl_bg_alpha": {
        "zh": "底板浓度", "ja": "背景の濃さ", "en": "Backplate density",
    },
    "lbl_shadow": {
        "zh": "文字轮廓", "ja": "文字の輪郭", "en": "Text outline",
    },
    "lbl_outline_w": {
        "zh": "轮廓粗细", "ja": "輪郭の太さ", "en": "Outline width",
    },
    "opacity_hint": {
        "zh": "底板浓度 0 = 完全透明，只有字。文字轮廓越强、粗细越大，背景再花也压得住。",
        "ja": "背景の濃さ 0 = 完全透明、文字だけになります。文字の輪郭が強いほど、背景が複雑でも読みやすくなります。",
        "en": "Backplate 0 = fully transparent, text only. A stronger, wider outline keeps text readable on busy backgrounds.",
    },
    "btn_reset": {
        "zh": "恢复默认", "ja": "既定に戻す", "en": "Reset",
    },
    "btn_close": {
        "zh": "关掉", "ja": "閉じる", "en": "Close",
    },
    "grp_language": {
        "zh": "语言", "ja": "言語", "en": "Language",
    },
    "lbl_language": {
        "zh": "language", "ja": "language", "en": "language",
    },
    "lang_zh": {
        "zh": "简体中文", "ja": "简体中文", "en": "简体中文",
    },
    "lang_ja": {
        "zh": "日本语", "ja": "日本语", "en": "日本语",
    },
    "lang_en": {
        "zh": "English", "ja": "English", "en": "English",
    },
    "lang_follow_system": {
        "zh": "跟随系统", "ja": "システムに従う", "en": "Follow system",
    },

    # ---------- 时钟日期 ----------
    "week_0": {"zh": "周一", "ja": "月", "en": "Mon"},
    "week_1": {"zh": "周二", "ja": "火", "en": "Tue"},
    "week_2": {"zh": "周三", "ja": "水", "en": "Wed"},
    "week_3": {"zh": "周四", "ja": "木", "en": "Thu"},
    "week_4": {"zh": "周五", "ja": "金", "en": "Fri"},
    "week_5": {"zh": "周六", "ja": "土", "en": "Sat"},
    "week_6": {"zh": "周日", "ja": "日", "en": "Sun"},
    "month_1": {"zh": "1月", "ja": "1月", "en": "Jan"},
    "month_2": {"zh": "2月", "ja": "2月", "en": "Feb"},
    "month_3": {"zh": "3月", "ja": "3月", "en": "Mar"},
    "month_4": {"zh": "4月", "ja": "4月", "en": "Apr"},
    "month_5": {"zh": "5月", "ja": "5月", "en": "May"},
    "month_6": {"zh": "6月", "ja": "6月", "en": "Jun"},
    "month_7": {"zh": "7月", "ja": "7月", "en": "Jul"},
    "month_8": {"zh": "8月", "ja": "8月", "en": "Aug"},
    "month_9": {"zh": "9月", "ja": "9月", "en": "Sep"},
    "month_10": {"zh": "10月", "ja": "10月", "en": "Oct"},
    "month_11": {"zh": "11月", "ja": "11月", "en": "Nov"},
    "month_12": {"zh": "12月", "ja": "12月", "en": "Dec"},

    # ---------- 快捷方式名 ----------
    "shortcut_clock": {
        "zh": "屏幕时钟", "ja": "スクリーンクロック", "en": "Screen Clock",
    },
    "shortcut_settings": {
        "zh": "时钟设置", "ja": "時計の設定", "en": "Clock Settings",
    },
    "shortcut_uninstall": {
        "zh": "卸载屏幕时钟", "ja": "スクリーンクロックをアンインストール",
        "en": "Uninstall Screen Clock",
    },

    # ---------- 安装器 ----------
    "installer_title": {
        "zh": "屏幕时钟 安装程序",
        "ja": "スクリーンクロック セットアップ",
        "en": "Screen Clock Setup",
    },
    "installer_sub": {
        "zh": "常驻屏幕角落的时间水印，开机自动启动。",
        "ja": "画面の隅に常駐する時刻ウォーターマーク。起動時に自動で開始します。",
        "en": "A time watermark that stays in the corner and starts automatically.",
    },
    "installer_always_top": {
        "zh": "它可以像Windows未激活一样始终保持在所有窗口前面。",
        "ja": "Windows の未アクティベーション表示のように、常にすべてのウィンドウの前面に留まります。",
        "en": "It can stay on top of all windows, just like an unactivated Windows watermark.",
    },
    "install_to": {"zh": "安装到", "ja": "インストール先", "en": "Install to"},
    "btn_browse": {"zh": "更改", "ja": "変更", "en": "Browse"},
    "install_note": {
        "zh": "装在 Program Files 下才能压住全屏窗口；换到别处会退化成普通的「总在最前」。",
        "ja": "Program Files にインストールすると全画面ウィンドウの上に表示できます。別の場所では通常の「最前面」になります。",
        "en": "Install under Program Files to overlay full-screen windows. Elsewhere it falls back to ordinary always-on-top.",
    },
    "cert_note": {
        "zh": "安装会创建一个自签名证书并加进受信任根，用它给程序签名——这是拿到系统级置顶权限的前提。卸载时会自动清掉这张证书。",
        "ja": "インストール時に自己署名証明書を作成して信頼済みルートに追加し、プログラムに署名します。これはシステムレベルの最前面表示に必要です。アンインストール時に証明書は削除されます。",
        "en": "Setup creates a self-signed certificate, trusts it and signs the program — required for the elevated overlay. Uninstall removes the certificate.",
    },
    "install_ready": {
        "zh": "点下面的按钮开始安装。", "ja": "下のボタンを押してインストールを開始します。",
        "en": "Press the button below to start installation.",
    },
    "btn_install": {"zh": "安装", "ja": "インストール", "en": "Install"},
    "btn_cancel": {"zh": "取消", "ja": "キャンセル", "en": "Cancel"},
    "btn_close": {"zh": "关闭", "ja": "閉じる", "en": "Close"},
    "btn_installing": {"zh": "安装中…", "ja": "インストール中…", "en": "Installing…"},
    "btn_done": {"zh": "完成", "ja": "完了", "en": "Done"},
    "btn_retry": {"zh": "重试", "ja": "再試行", "en": "Retry"},
    "msg_preparing": {"zh": "准备中…", "ja": "準備中…", "en": "Preparing…"},
    "choose_dir": {"zh": "选择安装位置", "ja": "インストール先を選択", "en": "Choose install folder"},
    "step_stop": {"zh": "停止正在运行的程序…", "ja": "実行中のプログラムを停止しています…", "en": "Stopping running programs…"},
    "step_extract": {"zh": "正在解压文件…", "ja": "ファイルを展開しています…", "en": "Extracting files…"},
    "step_sign": {"zh": "创建证书并签名…", "ja": "証明書を作成して署名しています…", "en": "Creating certificate and signing…"},
    "step_clean_old": {"zh": "清理旧版本…", "ja": "古いバージョンを削除しています…", "en": "Removing old version…"},
    "step_write": {"zh": "写入安装目录…", "ja": "インストール先に書き込んでいます…", "en": "Writing files…"},
    "step_shortcut": {"zh": "创建快捷方式…", "ja": "ショートカットを作成しています…", "en": "Creating shortcuts…"},
    "step_registry": {"zh": "登记卸载信息…", "ja": "アンインストール情報を登録しています…", "en": "Registering uninstall info…"},
    "step_launch": {"zh": "启动程序…", "ja": "プログラムを起動しています…", "en": "Launching…"},
    "step_finished": {"zh": "完成", "ja": "完了", "en": "Done"},
    "err_no_files": {"zh": "安装文件缺失，请重新下载安装包。", "ja": "インストールファイルが見つかりません。パッケージを再ダウンロードしてください。", "en": "Installation files are missing. Please download the package again."},
    "err_need_admin": {"zh": "需要管理员权限才能装到 Program Files。请右键安装包，选择以管理员身份运行。", "ja": "Program Files へのインストールには管理者権限が必要です。パッケージを右クリックして「管理者として実行」を選んでください。", "en": "Administrator rights are required to install into Program Files. Right-click the package and choose Run as administrator."},
    "err_sign": {"zh": "签名失败，装上去也启动不了，已中止。", "ja": "署名に失敗しました。インストールしても起動できないため中止します。", "en": "Signing failed. Installation aborted because the program would not start."},
    "err_launch_detail": {
        "zh": "文件都装好了，但启动没成功：%s\n桌面上的「屏幕时钟」是普通置顶版，照样能用。详细情况见 clock.log。",
        "ja": "ファイルはインストールされましたが、起動できませんでした：%s\nデスクトップの「スクリーンクロック」は通常の最前面表示版として使えます。詳細は clock.log をご覧ください。",
        "en": "Files installed, but launch failed: %s\nThe desktop shortcut still works as an ordinary always-on-top version. See clock.log for details.",
    },
    "msg_installed": {
        "zh": "装好了。屏幕角落应该出现了时钟。",
        "ja": "インストール完了です。画面の隅に時計が表示されるはずです。",
        "en": "Installed. The clock should appear in a corner of the screen.",
    },
    "err_install_fail": {"zh": "安装失败：%s", "ja": "インストール失敗：%s", "en": "Installation failed: %s"},
    "err_sign_component": {"zh": "调用签名组件失败: %r", "ja": "署名コンポーネントの呼び出しに失敗: %r", "en": "Failed to call signing component: %r"},
    "err_unknown": {"zh": "未知错误（返回码 %s）", "ja": "不明なエラー（終了コード %s）", "en": "Unknown error (exit code %s)"},
    "err_launch_no_process": {"zh": "启动后没看到进程，可能被系统拦下了（详见 clock.log）", "ja": "起動後にプロセスが見つかりません。システムにブロックされた可能性があります（clock.log を参照）", "en": "No process appeared after launch. It may have been blocked (see clock.log)"},
    "err_launch_failed": {"zh": "启动失败：%r", "ja": "起動失敗：%r", "en": "Launch failed: %r"},
}


def _system_lang():
    """读 Windows 用户首选 UI 语言，映射到三语之一。"""
    try:
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        code = _LCID_MAP.get(lcid)
        if code in SUPPORTED:
            return code
        # 退一步：看系统区域名里有没有 ja / zh
        primary = lcid & 0xFF
        if primary == 0x11:
            return "ja"
        if primary == 0x04:
            return "zh"
    except Exception:
        pass
    return DEFAULT


def _config_lang():
    """从 config.json 读用户选的语言。"""
    try:
        data_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ScreenClock")
        path = os.path.join(data_dir, "config.json")
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            code = cfg.get("language")
            if code in SUPPORTED:
                return code
    except Exception:
        pass
    return None


def detect_lang():
    """配置里选的优先；没选过就跟系统语言走。"""
    return _config_lang() or _system_lang()


def t(key, lang=None):
    """取一条文案。缺 key 或缺语言时退回中文，再退回 key 本身。"""
    lang = lang or detect_lang()
    entry = STRINGS.get(key)
    if not entry:
        return key
    if lang in entry:
        return entry[lang]
    if DEFAULT in entry:
        return entry[DEFAULT]
    return key
