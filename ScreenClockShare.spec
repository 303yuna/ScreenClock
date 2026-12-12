# -*- mode: python ; coding: utf-8 -*-
# 深度瘦身：安装器/时钟/守护三个独立入口，共用一套 _internal
# 注意：必须三个独立 Analysis（共用一个 Analysis 会导致 EXE 入口脚本错乱），
#       COLLECT 时把三份二进制合并去重，运行时目录仍只有一份。
import os

SRC = SPECPATH  # spec 文件所在目录，换台机器也能直接打包

EXCLUDES = [
    'numpy', 'pandas', 'scipy', 'matplotlib', 'PIL', 'tkinter',
    'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuick3D',
    'PySide6.QtQuickControls2', 'PySide6.QtQuickTemplates2',
    'PySide6.QtQuickWidgets', 'PySide6.QtGraphicalEffects',
    'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets',
    'PySide6.QtWebChannel', 'PySide6.QtWebSockets',
    'PySide6.QtMultimedia', 'PySide6.QtSpatialAudio', 'PySide6.QtTextToSpeech',
    'PySide6.QtBluetooth', 'PySide6.QtNfc', 'PySide6.QtPositioning',
    'PySide6.QtSerialPort', 'PySide6.QtCharts', 'PySide6.QtDataVisualization',
    'PySide6.QtPdf', 'PySide6.QtPdfWidgets',
    'PySide6.QtRemoteObjects', 'PySide6.QtScxml', 'PySide6.QtStateMachine',
    'PySide6.QtDesigner', 'PySide6.QtHelp',
    'PySide6.QtNetwork', 'PySide6.QtSvg', 'PySide6.QtOpenGL',
    'PySide6.QtOpenGLWidgets', 'PySide6.QtSql', 'PySide6.QtTest',
    'PySide6.QtXml', 'PySide6.QtDBus',
    'win32gui', 'win32ui', 'win32con', 'win32com', 'win32api',
    'pywintypes', 'pythoncom', 'win32clipboard', 'win32process',
]


def _keep(name):
    low = name.lower().replace('\\', '/')
    if low.endswith('.qm'):
        return False
    if '/imageformats/' in low and not low.endswith('qpng.dll'):
        return False
    if '/platforms/' in low and not low.endswith('qwindows.dll'):
        return False
    if '/tls/' in low or '/networkinformation/' in low:
        return False
    if '/pythonwin/' in low or '/pywin32_system32/' in low:
        return False
    base = low.rsplit('/', 1)[-1]
    drop = {
        'opengl32sw.dll', 'libcrypto-3-x64.dll', 'libssl-3-x64.dll',
        'qt6network.dll', 'qtnetwork.pyd', 'qt6svg.dll', 'qsvg.dll',
        'qsvgicon.dll', '_hashlib.pyd',
        'qt6opengl.dll', 'qopenglwidget.pyd', 'qt6openglwidgets.dll',
        'mfc140u.dll', 'pywintypes313.dll', 'pythoncom313.dll',
        'win32gui.pyd', 'win32ui.pyd', 'win32api.pyd', 'win32com.pyd',
    }
    return base not in drop


def make_analysis(script, extra_hidden=None):
    hidden = ['app_config', 'i18n']
    if extra_hidden:
        hidden += extra_hidden
    a = Analysis(
        [os.path.join(SRC, script)],
        pathex=[SRC],
        binaries=[],
        datas=[],
        hiddenimports=hidden,
        hookspath=[],
        hooksconfig={},
        runtime_hooks=[],
        excludes=EXCLUDES,
        noarchive=False,
        optimize=0,
    )
    a.binaries = [b for b in a.binaries if _keep(b[0])]
    return a


# ---- 四个独立 Analysis（时钟/安装器/守护/卸载）
a_clock = make_analysis('app.py',
    ['app_clock', 'app_settings', 'app_guard', 'app_uninstall', 'win32_compat'])
a_setup = make_analysis('installer.py', [])
a_guard = make_analysis('guard_main.py', ['app_guard'])
a_uninst = make_analysis('uninstall_main.py', ['app_uninstall'])

pyz_clock = PYZ(a_clock.pure)
pyz_setup = PYZ(a_setup.pure)
pyz_guard = PYZ(a_guard.pure)
pyz_uninst = PYZ(a_uninst.pure)

exe_clock = EXE(
    pyz_clock, a_clock.scripts, [],
    exclude_binaries=True, name='ScreenClock',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=True,
    console=False, disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
    uac_uiaccess=True, icon=os.path.join(SRC, 'app.ico'),
)

exe_setup = EXE(
    pyz_setup, a_setup.scripts, [],
    exclude_binaries=True, name='ScreenClockSetup',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=True,
    console=False, disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
    # asInvoker：自解压用 CreateProcess 启动它，带 requireAdministrator 会报错 740；
    # 提权由 installer.main 里 ShellExecute runas 自己做。
    icon=os.path.join(SRC, 'app.ico'),
)

exe_guard = EXE(
    pyz_guard, a_guard.scripts, [],
    exclude_binaries=True, name='ScreenClockGuard',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=True,
    console=False, disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
    icon=os.path.join(SRC, 'app.ico'),
)

exe_uninst = EXE(
    pyz_uninst, a_uninst.scripts, [],
    exclude_binaries=True, name='ScreenClockUninstall',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=True,
    console=False, disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
    # 卸载要删 Program Files，双击即提权
    uac_admin=True, icon=os.path.join(SRC, 'app.ico'),
)

# ---- 合并四份二进制，按 (name) 去重，只留一份 _internal
merged = {}
for a in (a_clock, a_setup, a_guard, a_uninst):
    for b in a.binaries:
        merged.setdefault(b[0], b)
all_binaries = list(merged.values())

# app.ico 放 _internal（installer 的 ICON_FILE 按这个路径找）
ico_path = os.path.join(SRC, 'app.ico')

# COLLECT 只认位置参数里的 TOC 三元组 (dest, src, typecode)
# base_library.zip 藏在 a.datas 里（编译期生成的 encodings 等核心模块），
# 必须一起带进 COLLECT，否则运行时报 "No module named 'encodings'" 秒退。
merged_data = {}
for a in (a_clock, a_setup, a_guard, a_uninst):
    for d in a.datas:
        if d[0].lower().endswith('.qm'):
            continue
        merged_data.setdefault(d[0], d)
all_datas = list(merged_data.values())
all_datas.append(('app.ico', ico_path, 'DATA'))

coll = COLLECT(
    exe_clock, exe_setup, exe_guard, exe_uninst,
    all_binaries, all_datas,
    strip=False, upx=True, upx_exclude=[],
    name='ScreenClockBundle',
)
