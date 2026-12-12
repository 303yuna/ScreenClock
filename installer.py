"""
屏幕时钟 · 安装程序（UIAccess 版）
装到 Program Files，自动生成自签名证书、信任它、给程序签名，
这样程序才能获得 UIAccess 权限，把窗口放到比"置顶"更高的合成层。
"""

import os
import sys
import json
import time
import shutil
import tempfile
import zipfile
import subprocess
import winreg

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon, QPixmap, QFont
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QFrame, QFileDialog, QComboBox
)

import i18n

# 安装器跑在提权前，此时还没有配置可用；detect_lang 会读系统首选 UI 语言。
# 面板上可以改，改完 Active 全局跟过去，安装/提权/写配置都用它。
LANG = i18n.detect_lang()

def _arg_lang():
    for a in sys.argv[1:]:
        if a.startswith("--lang="):
            code = a.split("=", 1)[1]
            if code in i18n.SUPPORTED:
                return code
    return None


def set_lang(code):
    global LANG
    if code in i18n.SUPPORTED:
        LANG = code


set_lang(_arg_lang() or LANG)
T = lambda key: i18n.t(key, LANG)

APP_TITLE = T("shortcut_clock")
APP_ID = "ScreenClock"
APP_EXE = "ScreenClock.exe"
GUARD_EXE = "ScreenClockGuard.exe"
UNINSTALL_EXE = "ScreenClockUninstall.exe"
VERSION = "1.2"
CERT_ROOT = "CN=ScreenClock Root CA"
CERT_LEAF = "CN=ScreenClock Code Signing"

if getattr(sys, "frozen", False):
    BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
else:
    BASE = os.path.dirname(os.path.abspath(__file__))

PAYLOAD = os.path.join(BASE, "payload.zip")
ICON_FILE = os.path.join(BASE, "app.ico")

DEFAULT_TARGET = os.path.join(
    os.environ.get("ProgramFiles", r"C:\Program Files"), "ScreenClock")

DETACHED = 0x00000008
CREATE_NO_WINDOW = 0x08000000
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ScreenClock"


# ------------------------------------------------------------------ 基础
def is_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _desktop():
    return os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")


def _start_menu():
    return os.path.join(os.environ.get("APPDATA", ""),
                        r"Microsoft\Windows\Start Menu\Programs")


def _startup():
    return os.path.join(os.environ.get("APPDATA", ""),
                        r"Microsoft\Windows\Start Menu\Programs\Startup")


def old_install_dir():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
            p = winreg.QueryValueEx(k, "InstallLocation")[0]
            return p if p and os.path.isdir(p) else None
    except Exception:
        return None


# ------------------------------------------------------------------ 签名
PS_TEMPLATE = r'''
$ErrorActionPreference = "Stop"
$rootSubject = "__ROOT__"
$leafSubject = "__LEAF__"
$exeList = @(__EXES__)
$cer = "__CER__"

# 先清掉旧的同名证书，避免堆一串（含上一版留下的单证书）
foreach ($s in @($rootSubject, $leafSubject, "CN=ScreenClock Self-Signed")) {
    Get-ChildItem Cert:\LocalMachine\Root | Where-Object { $_.Subject -eq $s } | Remove-Item -Force -ErrorAction SilentlyContinue
    Get-ChildItem Cert:\CurrentUser\My | Where-Object { $_.Subject -eq $s } | Remove-Item -Force -ErrorAction SilentlyContinue
}

# 1. 造一个根 CA（必须是 CA，能签发证书，否则系统不认这个信任锚）
$root = New-SelfSignedCertificate -Type Custom -Subject $rootSubject -KeySpec Signature -KeyExportPolicy Exportable -KeyUsage CertSign, CRLSign -CertStoreLocation Cert:\CurrentUser\My -TextExtension @("2.5.29.19={critical}{text}ca=1") -NotAfter (Get-Date).AddYears(20)

# 2. 用根 CA 签发一张代码签名证书
$leaf = New-SelfSignedCertificate -Type CodeSigningCert -Subject $leafSubject -Signer $root -CertStoreLocation Cert:\CurrentUser\My -NotAfter (Get-Date).AddYears(10)

# 3. 根证书装进本机受信任根
Export-Certificate -Cert $root -FilePath $cer -Type CERT -Force | Out-Null
Import-Certificate -FilePath $cer -CertStoreLocation Cert:\LocalMachine\Root | Out-Null

# 4. 用同一张叶证书给所有 exe 签名（必须在同一次调用里签完：
#    分多次调用会各自重建根证书，后一次把前一次的根从受信任根里删掉，
#    先签的 exe 签名链就断了，UIAccess 启动会被系统拒绝）
foreach ($target in $exeList) {
    Set-AuthenticodeSignature -FilePath $target -Certificate $leaf -HashAlgorithm SHA256 | Out-Null
}
Start-Sleep -Milliseconds 700
foreach ($target in $exeList) {
    $check = Get-AuthenticodeSignature -FilePath $target
    Write-Output ("STATUS=" + $check.Status)
    if ($check.Status -ne "Valid") {
        throw ("signature not valid: " + $target + " " + $check.Status + " " + $check.StatusMessage)
    }
}
Write-Output "DONE"
'''


def _run_ps(script, timeout=300):
    fd, path = tempfile.mkstemp(prefix="sc_sign_", suffix=".ps1")
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
            f.write(script)
        r = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path],
            capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return (r.returncode,
                r.stdout.decode("mbcs", "ignore"),
                r.stderr.decode("mbcs", "ignore"))
    finally:
        try:
            os.remove(path)
        except Exception:
            pass


def sign_exe(exe_paths, cer_path):
    """建根 CA、签发代码签名证书、信任根、一次给所有 exe 签名。
    exe_paths 可以是单个路径或路径列表。返回 (成功, 说明)。"""
    if isinstance(exe_paths, str):
        exe_paths = [exe_paths]
    # 拼成 PowerShell 数组字面量 @('a.exe','b.exe')，路径里的单引号要转义
    ps_list = ", ".join("'%s'" % p.replace("'", "''") for p in exe_paths)
    script = (PS_TEMPLATE
              .replace("__ROOT__", CERT_ROOT)
              .replace("__LEAF__", CERT_LEAF)
              .replace("__EXES__", ps_list)
              .replace("__CER__", cer_path))
    try:
        code, out, err = _run_ps(script)
    except Exception as e:
        return False, T("err_sign_component") % (e,)
    valid_count = out.count("STATUS=Valid")
    if "DONE" in out and valid_count == len(exe_paths):
        return True, ""
    detail = (err or out or "").strip().splitlines()
    return False, detail[-1] if detail else T("err_unknown") % code


def launch_test(exe_path, workdir):
    """装完试着拉起来。
    注意：uiAccess 程序不能用 CreateProcess 启动（会报 740 要求提权），
    必须走 shell，也就是让 explorer 代劳，以当前用户身份正常启动。"""
    try:
        subprocess.Popen(["explorer.exe", exe_path], close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        time.sleep(4)
        out = subprocess.run(["tasklist", "/fi", "IMAGENAME eq " + APP_EXE],
                             capture_output=True, creationflags=CREATE_NO_WINDOW)
        txt = out.stdout.decode("mbcs", "ignore").lower()
        if APP_EXE.lower() in txt:
            return True, ""
        return False, T("err_launch_no_process")
    except Exception as e:
        return False, T("err_launch_failed") % (e,)


# ------------------------------------------------------------------ 安装
def make_shortcut(path, exe_path, workdir, icon_path, args=""):
    """用系统 WScript.Shell 建快捷方式。

    原来走 win32com.client，会拉进整套 pywin32（pythoncom/pywintypes），
    单文件发行版不能假设目标机器有这些。PowerShell 的 WScript.Shell 是同一个
    COM 对象，效果完全一样，但不带任何 Python 运行时。
    """
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    src = icon_path if os.path.isfile(icon_path) else exe_path

    def q(s):
        return "'" + str(s).replace("'", "''") + "'"

    ps = (
        '$sh = New-Object -ComObject WScript.Shell\n'
        '$lnk = $sh.CreateShortcut(%s)\n'
        '$lnk.TargetPath = %s\n'
        '$lnk.Arguments = %s\n'
        '$lnk.WorkingDirectory = %s\n'
        '$lnk.Description = %s\n'
        '$lnk.IconLocation = %s\n'
        '$lnk.Save()\n' % (
            q(path), q(exe_path), q(args), q(workdir),
            q(APP_TITLE), q("%s,0" % src))
    )
    code, out, err = _run_ps(ps)
    if code != 0:
        _log("快捷方式失败: %s -> %s %s" % (path, err.strip(), out.strip()))


def write_registry(target, exe_path, uninstall_path=None):
    # 卸载指向独立的卸载 exe（带确认框、自己提权），老版本是 clock.exe --uninstall
    uninst = uninstall_path or os.path.join(target, UNINSTALL_EXE)
    if not os.path.isfile(uninst):
        uninst = exe_path
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_TITLE)
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, VERSION)
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, target)
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, "%s,0" % exe_path)
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, '"%s"' % uninst)
        winreg.SetValueEx(k, "QuietUninstallString", 0, winreg.REG_SZ,
                          '"%s" --uninstall' % uninst)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
        try:
            size = sum(os.path.getsize(os.path.join(dp, f))
                       for dp, _, fs in os.walk(target) for f in fs)
            winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD,
                              max(1, size // 1024))
        except Exception:
            pass


def _clear_dir(path):
    if not os.path.isdir(path):
        return
    for name in os.listdir(path):
        p = os.path.join(path, name)
        try:
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
            else:
                os.remove(p)
        except Exception:
            pass


def install_all(cb=None, target=None):
    if cb is None:
        cb = lambda v, t: None

    # 全程写日志，出问题能查到卡在哪一步
    log_path = os.path.join(tempfile.gettempdir(), "_screenclock_setup.log")
    try:
        with open(log_path, "w", encoding="utf-8") as f:
            f.write("")
    except Exception:
        pass

    def _log(s):
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write("%s\n" % s)
        except Exception:
            pass

    _user_cb = cb

    def cb(v, t):
        _log("  %3d%%  %s" % (v, t))
        _user_cb(v, t)

    target = os.path.abspath(target or DEFAULT_TARGET)
    exe_path = os.path.join(target, APP_EXE)
    guard_path = os.path.join(target, GUARD_EXE)
    cfg_path = os.path.join(target, "config.json")
    _log("=== 安装开始")
    _log("目标目录: %s" % target)
    _log("管理员: %s" % is_admin())

    # 两种形态都支持：
    #   新（单文件发行版）：自解压后三个 exe + _internal 就在 BASE 同目录，直接拷
    #   旧（上一版）：BASE 里只有一个 payload.zip，需要解压
    bundle_dir = os.path.dirname(os.path.abspath(sys.executable)) if getattr(
        sys, "frozen", False) else BASE
    clock_in_bundle = os.path.isfile(os.path.join(bundle_dir, APP_EXE)) and \
        os.path.isdir(os.path.join(bundle_dir, "_internal"))
    if not clock_in_bundle and not os.path.isfile(PAYLOAD):
        raise RuntimeError(T("err_no_files"))
    if not is_admin():
        raise RuntimeError(T("err_need_admin"))

    prev = old_install_dir()

    # 用户数据（配置）放在用户目录，Program Files 里写不了
    user_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ScreenClock")
    user_cfg = os.path.join(user_dir, "config.json")

    # 0. 保留用户设置。依次找：用户目录 -> 目标目录 -> 旧安装目录
    old_config = None
    for cand in (user_cfg, cfg_path,
                 os.path.join(prev, "config.json") if prev else None):
        if cand and os.path.isfile(cand):
            try:
                with open(cand, "rb") as f:
                    old_config = f.read()
                _log("沿用配置: %s" % cand)
                break
            except Exception:
                old_config = None

    # 1. 停掉正在跑的
    cb(3, T("step_stop"))
    for _n in (APP_EXE, GUARD_EXE):
        subprocess.run(["taskkill", "/f", "/im", _n],
                       capture_output=True, creationflags=CREATE_NO_WINDOW)
    time.sleep(1.0)

    # 2. 准备文件到临时目录，签名成功才往 Program Files 放
    cb(8, T("step_extract"))
    staging = tempfile.mkdtemp(prefix="sc_stage_")
    try:
        if clock_in_bundle:
            # 新形态：自解压已经把文件放好了，整目录拷到 staging
            # （排除安装器自己，它没必要装进 Program Files）
            for n in os.listdir(bundle_dir):
                if n.lower() == os.path.basename(sys.executable).lower():
                    continue
                src = os.path.join(bundle_dir, n)
                dst = os.path.join(staging, n)
                if os.path.isdir(src):
                    shutil.copytree(src, dst)
                else:
                    shutil.copyfile(src, dst)
        else:
            # 旧形态：单个 exe 内嵌 payload.zip
            with zipfile.ZipFile(PAYLOAD) as z:
                names = [n for n in z.namelist() if not n.endswith("/")]
                total = max(1, len(names))
                for i, n in enumerate(names):
                    z.extract(n, staging)
                    if i % 15 == 0:
                        cb(8 + int(i * 60 / total), T("step_extract"))

        icon_src = os.path.join(staging, "app.ico")
        if not os.path.isfile(icon_src):
            alt = os.path.join(staging, "_internal", "app.ico")
            if os.path.isfile(alt):
                icon_src = alt
        if os.path.isfile(ICON_FILE):
            shutil.copyfile(ICON_FILE, icon_src)

        # 3. 证书 + 签名：所有 exe 必须在同一次调用里签完。
        #    分开签会各自重建根证书，后一次把前一次的根从受信任根删掉，
        #    导致先签的时钟签名链断裂、UIAccess 启动被系统拒绝。
        cb(72, T("step_sign"))
        cer_path = os.path.join(tempfile.gettempdir(), "sc_cert.cer")
        to_sign = [os.path.join(staging, APP_EXE)]
        uninst_staged = os.path.join(staging, UNINSTALL_EXE)
        if os.path.isfile(uninst_staged):
            to_sign.append(uninst_staged)
        ok, msg = sign_exe(to_sign, cer_path)
        if not ok:
            _log("签名失败: %s" % msg)
            raise RuntimeError(T("err_sign") + "\n%s" % msg)
        _log("签名成功，证书: %s，共签 %d 个 exe" % (cer_path, len(to_sign)))

        # 4. 换路径时清掉旧位置
        if prev and os.path.abspath(prev).lower() != target.lower():
            cb(84, T("step_clean_old"))
            _clear_dir(prev)

        # 5. 落到目标目录
        cb(88, T("step_write"))
        _clear_dir(target)
        os.makedirs(target, exist_ok=True)
        shutil.copytree(staging, target, dirs_exist_ok=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    # 面板上选的语言写进配置：时钟日期、卸载确认框都跟着走，
    # 下次运行安装器也默认用这个语言。
    try:
        os.makedirs(user_dir, exist_ok=True)
        if old_config:
            try:
                data = json.loads(old_config.decode("utf-8"))
                if not isinstance(data, dict):
                    data = {}
            except Exception:
                data = {}
        else:
            data = {}
        data["language"] = LANG
        with open(user_cfg, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    # 安装目录里那份老的没用，删掉免得以后混淆
    try:
        if os.path.isfile(cfg_path):
            os.remove(cfg_path)
    except Exception:
        pass

    # 6. 快捷方式（名字跟随安装界面语言）
    cb(93, T("step_shortcut"))
    icon_dst = os.path.join(target, "app.ico")
    if not os.path.isfile(icon_dst):
        icon_dst = exe_path
    uninst_path = os.path.join(target, UNINSTALL_EXE)
    sc_clock = T("shortcut_clock") + ".lnk"
    sc_settings = T("shortcut_settings") + ".lnk"
    sc_uninstall = T("shortcut_uninstall") + ".lnk"
    make_shortcut(os.path.join(_desktop(), sc_clock), exe_path, target, icon_dst)
    make_shortcut(os.path.join(_desktop(), sc_settings), exe_path, target,
                  icon_dst, "--settings")
    make_shortcut(os.path.join(_start_menu(), APP_ID, sc_clock),
                  exe_path, target, icon_dst)
    make_shortcut(os.path.join(_start_menu(), APP_ID, sc_settings),
                  exe_path, target, icon_dst, "--settings")
    # 开始菜单放一个卸载入口，别人装完能自己找到
    if os.path.isfile(uninst_path):
        make_shortcut(os.path.join(_start_menu(), APP_ID, sc_uninstall),
                      uninst_path, target, icon_dst)
    make_shortcut(os.path.join(_startup(), sc_clock), guard_path, target, icon_dst)

    # 7. 注册表
    cb(97, T("step_registry"))
    write_registry(target, exe_path, uninst_path)

    # 8. 拉起来试一下，uiAccess 有没有生效这一步就知道
    cb(99, T("step_launch"))
    # 日志清空，下次开机写进来的是干净的一份
    try:
        lf = os.path.join(user_dir, "clock.log")
        if os.path.isfile(lf):
            os.remove(lf)
    except Exception:
        pass
    run_ok, run_err = launch_test(exe_path, target)
    _log("启动测试: %s" % ("成功" if run_ok else "失败 -> " + run_err))

    cb(100, T("step_finished"))
    _log("=== 安装结束")
    return target, exe_path, run_ok, run_err


class Worker(QThread):
    progress = Signal(int, str)
    finished_ok = Signal(bool, str)

    def __init__(self, target):
        super().__init__()
        self.target = target

    def run(self):
        try:
            t, exe, run_ok, run_err = install_all(
                lambda v, t: self.progress.emit(v, t), self.target)
            # ok=True 表示装完了；第二个参数是"装完但启动失败"的提示
            self.finished_ok.emit(True, "" if run_ok else run_err)
        except Exception as e:
            self.finished_ok.emit(False, str(e))


class Installer(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.target = DEFAULT_TARGET
        self.lang = LANG
        self._tr = []                 # (控件, 文案 key)，切语言只换文字，不重建
        self._btn_key = "btn_install"
        self._close_key = "btn_cancel"
        self._status_key = "install_ready"
        self._status_arg = None
        self.setWindowTitle(T("installer_title"))
        self.setWindowIcon(QIcon(ICON_FILE) if os.path.isfile(ICON_FILE) else QIcon())
        self.setFixedSize(540, 524)
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(10)

        top = QHBoxLayout()
        icon = QLabel()
        if os.path.isfile(ICON_FILE):
            pm = QPixmap(ICON_FILE).scaled(56, 56, Qt.KeepAspectRatio,
                                           Qt.SmoothTransformation)
            icon.setPixmap(pm)
        top.addWidget(icon)

        tx = QVBoxLayout()
        title = QLabel()
        self._tr.append((title, "shortcut_clock"))
        f = QFont()
        f.setPointSize(15)
        f.setBold(True)
        title.setFont(f)
        sub = QLabel()
        self._tr.append((sub, "installer_sub"))
        sub.setStyleSheet("color:#5F6670;font-size:12px;")
        sub.setWordWrap(True)
        always_top = QLabel()
        self._tr.append((always_top, "installer_always_top"))
        always_top.setStyleSheet("color:#5F6670;font-size:12px;")
        always_top.setWordWrap(True)
        tx.addWidget(title)
        tx.addWidget(sub)
        tx.addWidget(always_top)
        top.addSpacing(12)
        top.addLayout(tx, 1)
        lay.addLayout(top)

        # 语言：安装界面、快捷方式名、时钟日期、卸载确认框都跟着这个走
        lang_row = QHBoxLayout()
        lang_row.setSpacing(8)
        lang_cap = QLabel()
        self._tr.append((lang_cap, "lbl_language"))
        self.lb_lang_cap = lang_cap
        lang_cap.setFixedWidth(62 if LANG != "zh" else 56)
        self.cb_lang = QComboBox()
        for code in i18n.SUPPORTED:
            self.cb_lang.addItem(i18n.t("lang_" + code, LANG), code)
        li = self.cb_lang.findData(self.lang)
        self.cb_lang.setCurrentIndex(max(0, li))
        self.cb_lang.currentIndexChanged.connect(self._lang_changed)
        lang_row.addWidget(lang_cap)
        lang_row.addWidget(self.cb_lang)
        lang_row.addStretch(1)
        lay.addLayout(lang_row)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color:#E2E5E9;")
        lay.addWidget(line)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        cap = QLabel()
        self._tr.append((cap, "install_to"))
        self.lb_install_to = cap
        cap.setFixedWidth(62 if LANG != "zh" else 42)
        self.lb_path = QLabel()
        self.lb_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lb_path.setStyleSheet(
            "background:#F5F6F8;border:1px solid #DDE1E6;border-radius:4px;"
            "padding:4px 8px;color:#333A42;font-size:12px;")
        self.lb_path.setMinimumWidth(180)
        self.btn_browse = QPushButton()
        self._tr.append((self.btn_browse, "btn_browse"))
        self.btn_browse.setFixedWidth(74 if LANG != "zh" else 58)
        self.btn_browse.clicked.connect(self.choose_dir)
        path_row.addWidget(cap)
        path_row.addWidget(self.lb_path, 1)
        path_row.addWidget(self.btn_browse)
        lay.addLayout(path_row)
        self._show_path()

        note = QLabel()
        self._tr.append((note, "install_note"))
        note.setWordWrap(True)
        note.setStyleSheet("color:#8A9099;font-size:11px;")
        note.setContentsMargins(50, 0, 0, 0)
        lay.addWidget(note)

        cert_note = QLabel()
        self._tr.append((cert_note, "cert_note"))
        cert_note.setWordWrap(True)
        cert_note.setStyleSheet("color:#9AA0A8;font-size:11px;")
        cert_note.setContentsMargins(50, 0, 0, 0)
        lay.addWidget(cert_note)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        lay.addWidget(self.bar)

        self.lb_status = QLabel()
        self.lb_status.setWordWrap(True)
        self.lb_status.setStyleSheet("color:#4A5058;font-size:12px;")
        lay.addWidget(self.lb_status)

        lay.addStretch(1)

        row = QHBoxLayout()
        self.btn = QPushButton()
        self.btn.setFixedSize(110, 34)
        self.btn.setDefault(True)
        self.btn.clicked.connect(self.start)
        self.btn_close = QPushButton()
        self.btn_close.setFixedSize(80, 34)
        self.btn_close.clicked.connect(self.close)
        row.addStretch(1)
        row.addWidget(self.btn_close)
        row.addWidget(self.btn)
        lay.addLayout(row)
        self._retranslate()

    def _retranslate(self):
        """只换文字，不动控件和布局——重建布局在实测里会白屏。"""
        self.setWindowTitle(T("installer_title"))
        for w, key in self._tr:
            w.setText(T(key))
        for i, code in enumerate(i18n.SUPPORTED):
            self.cb_lang.setItemText(i, T("lang_" + code))
        self.lb_lang_cap.setFixedWidth(62 if LANG != "zh" else 56)
        self.lb_install_to.setFixedWidth(62 if LANG != "zh" else 42)
        self.btn_browse.setFixedWidth(74 if LANG != "zh" else 58)
        self.btn.setText(T(self._btn_key))
        self.btn_close.setText(T(self._close_key))
        if self._status_arg is None:
            self.lb_status.setText(T(self._status_key))
        else:
            self.lb_status.setText(T(self._status_key) % self._status_arg)

    def _lang_changed(self, *_):
        code = self.cb_lang.currentData()
        if code not in i18n.SUPPORTED or code == self.lang:
            return
        self.lang = code
        set_lang(code)
        self._retranslate()

    def _show_path(self):
        p = self.target
        avail = max(120, self.lb_path.width() - 26)
        fm = self.lb_path.fontMetrics()
        if fm.horizontalAdvance(p) > avail:
            p = "…" + p[-30:]
        self.lb_path.setText(p)
        self.lb_path.setToolTip(self.target)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._show_path()

    def choose_dir(self):
        d = QFileDialog.getExistingDirectory(self, T("choose_dir"),
                                             os.path.dirname(self.target))
        if not d:
            return
        base = os.path.normpath(d)
        if os.path.basename(base).lower() != APP_ID.lower():
            base = os.path.join(base, APP_ID)
        self.target = base
        self._show_path()

    def start(self):
        self.btn.setEnabled(False)
        self.btn_close.setEnabled(False)
        self.btn_browse.setEnabled(False)
        self.cb_lang.setEnabled(False)
        self._btn_key = "btn_installing"
        self._status_key = "msg_preparing"
        self._status_arg = None
        self.btn.setText(T(self._btn_key))
        self.lb_status.setText(T(self._status_key))
        self.worker = Worker(self.target)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished_ok.connect(self.on_done)
        self.worker.start()

    def on_progress(self, val, text):
        self.bar.setValue(val)
        self.lb_status.setText(text)

    def on_done(self, ok, err):
        if ok:
            self.bar.setValue(100)
            self._btn_key = "btn_done"
            self._close_key = "btn_close"
            self._status_key = "err_launch_detail" if err else "msg_installed"
            self._status_arg = err or None
            self.btn.setEnabled(True)
            self.btn.clicked.disconnect()
            self.btn.clicked.connect(self.close)
            self.btn_close.setEnabled(True)
        else:
            self._btn_key = "btn_retry"
            self._status_key = "err_install_fail"
            self._status_arg = err
            self.btn.setEnabled(True)
            self.btn_close.setEnabled(True)
            self.btn_browse.setEnabled(True)
            self.cb_lang.setEnabled(True)
            self.btn.clicked.disconnect()
            self.btn.clicked.connect(self.start)
        self._retranslate()


def _prep_elevated_copy():
    """提权前把整个 bundle 复制到稳定目录。

    自解压包（IExpress）会把文件解到随机临时目录，提权后的新进程若还
    指着那个目录，等安装器释放临时目录时就找不到文件了。先拷到
    %LOCALAPPDATA%\\ScreenClock\\_setup，再让提权进程从那里跑。
    """
    src = os.path.dirname(os.path.abspath(sys.executable)) if getattr(
        sys, "frozen", False) else BASE
    dst = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()),
                       "ScreenClock", "_setup")
    try:
        if os.path.isdir(dst):
            shutil.rmtree(dst, ignore_errors=True)
        os.makedirs(dst, exist_ok=True)
        for n in os.listdir(src):
            s = os.path.join(src, n)
            d = os.path.join(dst, n)
            if os.path.isdir(s):
                shutil.copytree(s, d)
            else:
                shutil.copyfile(s, d)
        return os.path.join(dst, os.path.basename(sys.executable))
    except Exception as e:
        _log("准备提权副本失败: %r" % (e,))
        return None


def main():
    if not is_admin():
        try:
            import ctypes
            exe = _prep_elevated_copy() or sys.executable
            # 把原始源目录告诉提权后的进程（它可能已从临时目录换成稳定副本）
            src_dir = os.path.dirname(os.path.abspath(sys.executable)) if getattr(
                sys, "frozen", False) else BASE
            args = ' '.join('"%s"' % a for a in sys.argv[1:])
            ctypes.windll.shell32.ShellExecuteW(
                None, "runas", exe, args, src_dir, 1)
        except Exception:
            pass
        sys.exit(0)

    if "--silent" in sys.argv:
        target = DEFAULT_TARGET
        for i, a in enumerate(sys.argv):
            if a == "--dir" and i + 1 < len(sys.argv):
                target = sys.argv[i + 1]
        log_path = os.path.join(os.environ.get("TEMP", "."), "_screenclock_setup.log")
        try:
            with open(log_path, "w", encoding="utf-8") as f:
                t, exe, run_ok, run_err = install_all(
                    lambda v, x: f.write("%d %s\n" % (v, x)), target)
            if not run_ok:
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write("启动失败: %s\n" % run_err)
            sys.exit(0 if run_ok else 2)
        except Exception as e:
            try:
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write("ERROR %r\n" % (e,))
            except Exception:
                pass
            sys.exit(1)

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    w = Installer()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
