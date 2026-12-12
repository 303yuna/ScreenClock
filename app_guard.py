"""
ScreenClock 守护模式（默认模式，双击程序就是它）
两件事：把时钟拉起来，然后盯着它，掉了就再拉。
不加载 Qt，不画任何东西，占内存很小。
"""

import os
import sys
import time
import ctypes
import subprocess
from ctypes import wintypes

from app_config import APP_DIR, log

DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
SYNCHRONIZE = 0x00100000
ERROR_ALREADY_EXISTS = 183

# 时钟进程持有的那个互斥体名字（app_clock 里创建）
CLOCK_MUTEX = "ScreenClockWatermark_Single"
GUARD_MUTEX = "ScreenClockGuard_SingleInstance"

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenMutexW.restype = wintypes.HANDLE
kernel32.CreateMutexW.restype = wintypes.HANDLE

_guard_handle = None


def _clock_process_alive():
    """兜底：数进程名。互斥体跨权限打不开时靠这个，避免误判后反复拉起。"""
    try:
        import subprocess
        out = subprocess.run(
            ["tasklist", "/fi", "IMAGENAME eq %s" % CLOCK_EXE_NAME, "/nh"],
            capture_output=True, timeout=8, creationflags=0x08000000)
        txt = (out.stdout or b"").decode("mbcs", "ignore").lower()
        return CLOCK_EXE_NAME.lower() in txt
    except Exception:
        return False


def clock_alive():
    """时钟活着的话，它的单实例互斥体就还在。
    互斥体优先；跨完整性级别打不开时退回数进程，绝不因为检测失败就多拉一个。"""
    try:
        h = kernel32.OpenMutexW(SYNCHRONIZE, False, CLOCK_MUTEX)
        if h:
            kernel32.CloseHandle(h)
            return True
    except Exception:
        pass
    return _clock_process_alive()


def guard_running():
    """守护自己也只留一个。句柄必须留住，否则锁跟着被回收。"""
    global _guard_handle
    try:
        _guard_handle = kernel32.CreateMutexW(None, False, GUARD_MUTEX)
        return ctypes.get_last_error() == ERROR_ALREADY_EXISTS
    except Exception:
        return False


CLOCK_EXE_NAME = "ScreenClock.exe"
GUARD_EXE_NAME = "ScreenClockGuard.exe"


def _target_exe(name):
    """打包后两个 exe 并排放在安装目录里。开发模式下退回 python + app.py。"""
    if getattr(sys, "frozen", False):
        p = os.path.join(APP_DIR, name)
        if os.path.isfile(p):
            return p
    return None


def _shell_launch(exe_path, extra_args=""):
    """带 uiAccess 的程序不能用 CreateProcess 启动（系统回 740 要求提升），
    必须走 shell。ShellExecuteW 就是那条路，返回值 > 32 才算成功。"""
    try:
        import ctypes
        if exe_path:
            exe, args = exe_path, extra_args
        else:
            exe = sys.executable
            args = ('"%s" %s' % (os.path.join(APP_DIR, "app.py"), extra_args)).strip()
        h = ctypes.windll.shell32.ShellExecuteW(
            None, "open", exe, args, APP_DIR, 1)
        ok = int(h) > 32
        if not ok:
            log("shell 启动失败 (%s)，返回 %s" % (os.path.basename(exe), h))
        return ok
    except Exception as e:
        log("shell 启动异常: %r" % (e,))
        return False


def launch_clock():
    """守护用：把时钟叫起来。"""
    return _shell_launch(_target_exe(CLOCK_EXE_NAME), "")


def launch_guard():
    """时钟用：反过来把守护叫起来。"""
    return _shell_launch(_target_exe(GUARD_EXE_NAME), "")


def ensure_clock():
    """需要的时候把时钟叫起来。"""
    if not clock_alive():
        launch_clock()
        return True
    return False


_last_guard_launch = 0.0


def ensure_guard():
    """时钟那边反过来看着守护。两边互相兜底，谁挂了另一个给拉起来。"""
    global _last_guard_launch
    try:
        h = kernel32.OpenMutexW(SYNCHRONIZE, False, GUARD_MUTEX)
        if h:
            kernel32.CloseHandle(h)
            return False
        now = time.time()
        if now - _last_guard_launch < 60:   # 防止拉起来又秒挂，反复猛拉
            return False
        _last_guard_launch = now
        return launch_guard()
    except Exception:
        return False


def run():
    if guard_running():
        return

    if not clock_alive():
        launch_clock()
        time.sleep(4)

    while True:
        try:
            if not clock_alive():
                launch_clock()
                time.sleep(5)
        except Exception:
            pass
        time.sleep(2)
