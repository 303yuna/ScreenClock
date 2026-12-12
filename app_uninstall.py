"""
ScreenClock 停止 / 卸载
"""

import os
import sys
import time
import shutil
import subprocess

from app_config import APP_DIR, log
import i18n

APP_NAME = "ScreenClock"

# 快捷方式名跟着安装时的系统语言走，卸载时三种语言的名字都删一遍。
SHORTCUT_CLOCK = set()
SHORTCUT_SETTINGS = set()
SHORTCUT_UNINSTALL = set()
for _code in i18n.SUPPORTED:
    SHORTCUT_CLOCK.add(i18n.t("shortcut_clock", _code) + ".lnk")
    SHORTCUT_SETTINGS.add(i18n.t("shortcut_settings", _code) + ".lnk")
    SHORTCUT_UNINSTALL.add(i18n.t("shortcut_uninstall", _code) + ".lnk")

DETACHED_PROCESS = 0x00000008


def _desktop_dir():
    try:
        return os.path.join(os.environ["USERPROFILE"], "Desktop")
    except Exception:
        return None


def _start_menu_dir():
    try:
        return os.path.join(os.environ["APPDATA"],
                            r"Microsoft\Windows\Start Menu\Programs")
    except Exception:
        return None


def _startup_dir():
    try:
        return os.path.join(os.environ["APPDATA"],
                            r"Microsoft\Windows\Start Menu\Programs\Startup")
    except Exception:
        return None


def _shortcut_locations():
    """所有我们可能放过快捷方式的地方。"""
    out = []
    d = _desktop_dir()
    sm = _start_menu_dir()
    su = _startup_dir()
    for name in SHORTCUT_CLOCK | SHORTCUT_SETTINGS | SHORTCUT_UNINSTALL:
        if d:
            out.append(os.path.join(d, name))
        if sm:
            out.append(os.path.join(sm, APP_NAME, name))
        if su and name in SHORTCUT_CLOCK:
            out.append(os.path.join(su, name))
    return out


def stop_all(quiet=True):
    """停掉时钟和守护。两者会互相拉起，所以要多扫几遍。
    注意排除自己——大家进程名都叫 ScreenClock.exe。"""
    my_pid = os.getpid()
    for _ in range(4):
        for name in ("ScreenClock.exe", "ScreenClockGuard.exe"):
            try:
                subprocess.run(
                    ["taskkill", "/f", "/im", name, "/fi", "PID ne %d" % my_pid],
                    capture_output=True, creationflags=0x08000000)
            except Exception:
                pass
        time.sleep(0.4)
    if not quiet:
        log("已停止")


def _remove_shortcuts():
    for p in _shortcut_locations():
        try:
            if os.path.isfile(p):
                os.remove(p)
        except Exception:
            pass
    sm = _start_menu_dir()
    if sm:
        folder = os.path.join(sm, APP_NAME)
        try:
            if os.path.isdir(folder) and not os.listdir(folder):
                os.rmdir(folder)
        except Exception:
            pass


def _remove_registry():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
                            0, winreg.KEY_ALL_ACCESS) as k:
            pass
        winreg.DeleteKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ScreenClock")
    except Exception:
        pass
    # 老版本可能写在 Run 里，一并清掉
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run",
                            0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, "ScreenClock")
    except Exception:
        pass


def _is_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _remove_cert():
    """删掉安装时创建的两张证书（根 CA + 代码签名），免得在受信任根里留垃圾。"""
    script = (
        '$subs = @("CN=ScreenClock Root CA", "CN=ScreenClock Code Signing", '
        '"CN=ScreenClock Self-Signed")\r\n'
        'foreach ($s in $subs) {\r\n'
        '  Get-ChildItem Cert:\\LocalMachine\\Root | Where-Object { $_.Subject -eq $s } | '
        'Remove-Item -Force -ErrorAction SilentlyContinue\r\n'
        '  Get-ChildItem Cert:\\CurrentUser\\My | Where-Object { $_.Subject -eq $s } | '
        'Remove-Item -Force -ErrorAction SilentlyContinue\r\n'
        '}\r\n'
    )
    tmp = os.path.join(os.environ.get("TEMP", APP_DIR), "_sc_cert_rm.ps1")
    try:
        with open(tmp, "w", encoding="utf-8-sig") as f:
            f.write(script)
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", tmp],
            capture_output=True, timeout=60, creationflags=0x08000000)
    except Exception:
        pass
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass


def _delayed_remove_dir():
    """自己删自己所在的目录，得交给一个等下才跑的 bat。"""
    try:
        tmp = os.path.join(os.environ.get("TEMP", APP_DIR), "_sc_uninstall.bat")
        lines = [
            "@echo off",
            "timeout /t 2 /nobreak >nul",
            # 守护会反复把时钟拉起来，必须先杀守护再杀时钟，且重复几轮
            "taskkill /f /im ScreenClockGuard.exe >nul 2>&1",
            "taskkill /f /im ScreenClock.exe >nul 2>&1",
            "timeout /t 1 /nobreak >nul",
            "for /L %%i in (1,1,12) do (",
            "  taskkill /f /im ScreenClockGuard.exe >nul 2>&1",
            "  taskkill /f /im ScreenClock.exe >nul 2>&1",
            f'  rmdir /s /q "{APP_DIR}" >nul 2>&1',
            f'  if not exist "{APP_DIR}" goto :done',
            "  ping -n 2 127.0.0.1 >nul",
            ")",
            ":done",
            'del /f /q "%~f0"',
        ]
        with open(tmp, "w", encoding="mbcs", errors="ignore") as f:
            f.write("\r\n".join(lines) + "\r\n")
        subprocess.Popen(["cmd", "/c", tmp], creationflags=DETACHED_PROCESS,
                         close_fds=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as e:
        log("卸载清理失败: %r" % (e,))
        return False


def _remove_userdata():
    """配置和日志在用户目录，一并清掉。"""
    try:
        from app_config import DATA_DIR
        if os.path.isdir(DATA_DIR):
            shutil.rmtree(DATA_DIR, ignore_errors=True)
    except Exception:
        pass


def run():
    """完整卸载。装在 Program Files 下，得先提权。"""
    if not _is_admin():
        try:
            import ctypes
            ctypes.windll.shell32.ShellExecuteW(
                None, "runas", sys.executable, "--uninstall", None, 1)
        except Exception:
            pass
        sys.exit(0)

    stop_all()
    time.sleep(0.6)
    _remove_shortcuts()
    _remove_registry()
    _remove_cert()
    _remove_userdata()
    _delayed_remove_dir()
    sys.exit(0)
