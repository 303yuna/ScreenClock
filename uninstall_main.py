"""
屏幕时钟 · 独立卸载程序

打包成 ScreenClockUninstall.exe，manifest 是 requireAdministrator，
双击即提权。带一个确认框，用户点「是」才真正卸载。
三语文本在 i18n 里，按配置/系统语言自动选。
"""

import os
import sys
import ctypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app_config import log                      # noqa: E402
import i18n                                      # noqa: E402


MB_YESNO = 0x4
MB_ICONQUESTION = 0x20
MB_ICONWARNING = 0x30
MB_TOPMOST = 0x00040000
MB_SETFOREGROUND = 0x00010000
IDYES = 6


def _message(text, caption, flags):
    """MessageBoxW，返回按钮 ID。"""
    try:
        return ctypes.windll.user32.MessageBoxW(
            0, text, caption, flags | MB_TOPMOST | MB_SETFOREGROUND)
    except Exception:
        return 0


def main():
    lang = i18n.detect_lang()
    log("===== 卸载程序启动 pid=%d lang=%s =====" % (os.getpid(), lang))

    # 静默卸载（系统「静默卸载」调用）：--uninstall 或 --silent 跳过确认框
    args = sys.argv[1:]
    silent = "--uninstall" in args or "--silent" in args
    if not silent:
        caption = i18n.t("uninstall_title", lang)
        text = i18n.t("uninstall_confirm", lang)
        answer = _message(text, caption, MB_YESNO | MB_ICONQUESTION)
        if answer != IDYES:
            log("用户取消卸载")
            return

    from app_uninstall import run
    run()  # 内部会清理进程/目录/快捷方式/注册表/证书，然后 sys.exit(0)


if __name__ == "__main__":
    main()
