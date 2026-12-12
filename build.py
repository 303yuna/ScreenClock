"""
一键打包单文件安装包。

用法（在本目录打开命令行）：
    python build.py

产出：
    dist/屏幕时钟安装包.exe   —— 双击即装、内置证书、约 36MB

需要：Python 3.10+、PySide6 6.x、PyInstaller 6.x
    pip install PySide6 pyinstaller

打包分三步：
    1. ScreenClockShare.spec      —— 时钟/守护/安装器/卸载器四个 exe，共用一套 _internal
    2. 把整个 ScreenClockBundle 目录压成 dist/bundle.zip
    3. 屏幕时钟安装包.spec —— 极简引导器内嵌 bundle.zip，产出单个 exe
"""

import os
import sys
import shutil
import zipfile
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE_DIR = os.path.join(HERE, "dist", "ScreenClockBundle")
BUNDLE_ZIP = os.path.join(HERE, "dist", "bundle.zip")


def run(args):
    print("+", " ".join(args), flush=True)
    subprocess.run(args, cwd=HERE, check=True)


def pyinstaller(spec):
    run([sys.executable, "-m", "PyInstaller", spec, "--noconfirm", "--clean"])


def make_bundle_zip():
    n = 0
    with zipfile.ZipFile(BUNDLE_ZIP, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=9) as z:
        for root, _dirs, files in os.walk(BUNDLE_DIR):
            for f in files:
                p = os.path.join(root, f)
                z.write(p, os.path.relpath(p, BUNDLE_DIR).replace(os.sep, "/"))
                n += 1
    print("bundle: %d 文件, %d 字节" % (n, os.path.getsize(BUNDLE_ZIP)))


def main():
    # 1. 四件套 + 共用运行时
    pyinstaller("ScreenClockShare.spec")

    # 2. 压成 zip
    if not os.path.isdir(BUNDLE_DIR):
        raise SystemExit("找不到 %s，第 1 步打包失败" % BUNDLE_DIR)
    make_bundle_zip()

    # 3. 引导器内嵌 zip，产出单 exe
    pyinstaller("屏幕时钟安装包.spec")

    out = os.path.join(HERE, "dist", "屏幕时钟安装包.exe")
    print("\n完成：%s (%d 字节)" % (out, os.path.getsize(out)))


if __name__ == "__main__":
    main()
