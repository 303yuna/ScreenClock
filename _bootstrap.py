"""
单文件安装包的引导器（替代 iexpress 自解压壳）。

自己只带 Python 标准库（约 9MB），内嵌 bundle.zip（时钟三件套 + 一套
共用运行时）。双击后：
  1. 把 bundle.zip 解压到稳定目录 %LOCALAPPDATA%\\ScreenClock\\setup_files
  2. 用 ShellExecute 启动里面的 ScreenClockSetup.exe
安装器自己会提权、建证书、签名、装到 Program Files。

不联网、不写注册表、不碰系统，只做解压和转发。
"""

import os
import sys
import shutil
import zipfile
import tempfile
import ctypes


def _log(msg):
    try:
        p = os.path.join(tempfile.gettempdir(), "_screenclock_bootstrap.log")
        with open(p, "a", encoding="utf-8") as f:
            f.write("%s\n" % msg)
    except Exception:
        pass


def main():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    zpath = os.path.join(base, "bundle.zip")
    _log("bootstrap start, zip=%s exists=%s" % (zpath, os.path.isfile(zpath)))

    if not os.path.isfile(zpath):
        return

    dst = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()),
                       "ScreenClock", "setup_files")
    try:
        if os.path.isdir(dst):
            shutil.rmtree(dst, ignore_errors=True)
        os.makedirs(dst, exist_ok=True)
        with zipfile.ZipFile(zpath) as z:
            z.extractall(dst)
        _log("extracted to %s" % dst)
    except Exception as e:
        _log("extract FAIL: %r" % (e,))
        return

    setup = os.path.join(dst, "ScreenClockSetup.exe")
    if not os.path.isfile(setup):
        _log("setup exe missing")
        return
    try:
        # ShellExecute：setup 是 asInvoker，它自己会走 runas 提权
        h = ctypes.windll.shell32.ShellExecuteW(
            None, "open", setup, "", dst, 1)
        _log("launch setup ret=%s" % h)
    except Exception as e:
        _log("launch FAIL: %r" % (e,))


if __name__ == "__main__":
    main()
