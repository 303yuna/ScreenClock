"""
纯 ctypes 替代 pywin32（win32gui/win32ui/win32con）。

目的：甩掉 win32ui.pyd 对 mfc140u.dll 的硬依赖，以及整套 pywin32
运行时（pythoncom/pywintypes/各 pyd）。这些是单文件发行版里不能假设
目标机器装了的东西——不做这一层，就得把 MFC 运行库一起塞进包里。

只实现时钟真正用到的几个函数，签名按 Win32 SDK 严格声明。
"""

import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0

# ---- 函数签名（64 位句柄必须声明，否则会被截断成 int）
user32.GetDesktopWindow.restype = wintypes.HWND
user32.GetWindowDC.argtypes = [wintypes.HWND]
user32.GetWindowDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL

gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                         ctypes.c_int, ctypes.c_int, wintypes.HDC,
                         ctypes.c_int, ctypes.c_int, wintypes.DWORD]
gdi32.BitBlt.restype = wintypes.BOOL
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteDC.restype = wintypes.BOOL


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wintypes.BOOL


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER),
                ("bmiColors", wintypes.DWORD * 3)]


gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT,
                            wintypes.UINT, ctypes.c_void_p,
                            ctypes.POINTER(BITMAPINFO), wintypes.UINT]
gdi32.GetDIBits.restype = ctypes.c_int


def GetDesktopWindow():
    return user32.GetDesktopWindow()


def GetWindowDC(hwnd):
    return user32.GetWindowDC(hwnd)


def ReleaseDC(hwnd, hdc):
    return user32.ReleaseDC(hwnd, hdc)


def IsWindowVisible(hwnd):
    return bool(user32.IsWindowVisible(hwnd))


def IsIconic(hwnd):
    return bool(user32.IsIconic(hwnd))


def GetWindowRect(hwnd):
    r = RECT()
    if user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return (r.left, r.top, r.right, r.bottom)
    return (0, 0, 0, 0)


# ---- 前台窗口（判断时钟是不是压到别人家的窗口 / 游戏 UI 上）
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int

_SHELL_CLASSES = (
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
    "ApplicationManager", "MultitaskingViewFrame", "ForegroundStaging",
    "Windows.UI.Core.CoreWindow", "XamlExplorerHost", "SysListView32",
)


def foreground_window_rect():
    """真正的前台应用窗口矩形；桌面/任务栏/开始菜单这类 shell 窗口返回 None。"""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    cn = buf.value or ""
    if cn.startswith(_SHELL_CLASSES):
        return None
    r = RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    if r.right - r.left <= 0 or r.bottom - r.top <= 0:
        return None
    return (r.left, r.top, r.right, r.bottom)


def _srgb_to_linear(c):
    x = c / 255.0
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4


_SRGB_TO_LINEAR = tuple(_srgb_to_linear(i) for i in range(256))


def linear_to_L(y):
    """线性光亮度 0~1 → CIELAB L*（0~100），感知上均匀的黑→白曲线。"""
    if y <= 0.008856:
        L = 903.3 * y
    else:
        L = 116.0 * (y ** (1.0 / 3.0)) - 16.0
    return max(0.0, min(100.0, L))


def lightness_score(L, V):
    """感知亮度 L*（0~100）和明度 V（HSB 的 B，0~100）合成一个判断分。

    亮度来自线性光 Rec.709 + CIELAB L*，决定黄比蓝亮这类差异；
    明度是颜色自带的 V=max(R,G,B)，补上饱和度高的颜色自身看着发亮的部分。
    明度只占一小份：纯蓝 V=100 但感知上很暗，不能让明度盖过亮度。
    """
    return 0.88 * L + 0.12 * V


def grab_stats(x, y, w, h, step=3):
    """抓屏幕一块，返回像素统计；失败返回 None。

    逐像素按 sRGB EOTF 解到线性光，算 CIELAB L*（感知亮度，0~100）和
    HSB 明度 V=max(R,G,B)/255；综合分 = 0.88*L* + 0.12*V。

    返回 dict：
      light  —— 平均综合分 0~100
      dark   —— 暗像素（L* < 35）占比，判断压在深色物体上
      bright —— 亮像素（L* > 70）占比
      spread —— L* 的 90 分位减 10 分位，越大说明这块背景越花
      n      —— 采样点数
    取样方式不变（32bpp DIB 每 step 像素取 1），不碰 mfc140u.dll。
    """
    hdesk = user32.GetDesktopWindow()
    hdc = user32.GetWindowDC(hdesk)
    if not hdc:
        return None
    srcdc = memdc = bmp = old = None
    try:
        srcdc = gdi32.CreateCompatibleDC(hdc)
        memdc = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
        if not (srcdc and memdc and bmp):
            return None
        old = gdi32.SelectObject(memdc, bmp)
        if not gdi32.BitBlt(memdc, 0, 0, w, h, hdc, x, y, SRCCOPY):
            return None

        bi = BITMAPINFO()
        bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.bmiHeader.biWidth = w
        bi.bmiHeader.biHeight = h          # 正数 = bottom-up
        bi.bmiHeader.biPlanes = 1
        bi.bmiHeader.biBitCount = 32
        bi.bmiHeader.biCompression = 0     # BI_RGB

        stride = ((w * 32 + 31) // 32) * 4
        size = stride * h
        buf = (ctypes.c_ubyte * size)()
        got = gdi32.GetDIBits(memdc, bmp, 0, h, buf,
                              ctypes.byref(bi), DIB_RGB_COLORS)
        if got <= 0:
            return None

        samples = []
        total_v = 0
        lut = _SRGB_TO_LINEAR
        for i in range(0, size - 2, 4 * step):
            b, g, r = buf[i], buf[i + 1], buf[i + 2]
            yv = 0.2126 * lut[r] + 0.7152 * lut[g] + 0.0722 * lut[b]
            samples.append((linear_to_L(yv), yv))
            total_v += max(r, g, b)
        n = len(samples)
        if not n:
            return None
        mean_v = total_v / n / 255.0 * 100.0
        mean_l = sum(p[0] for p in samples) / n
        samples.sort()
        i10 = int((n - 1) * 0.1)
        i90 = int((n - 1) * 0.9)
        p10, p90 = samples[i10][0], samples[i90][0]
        return {
            "light": lightness_score(mean_l, mean_v),
            "dark": sum(1 for p in samples if p[0] < 35.0) / n,
            "bright": sum(1 for p in samples if p[0] > 70.0) / n,
            "spread": p90 - p10,
            "y_lo": samples[i10][1],   # 暗端像素的线性亮度
            "y_hi": samples[i90][1],   # 亮端像素的线性亮度
            "n": n,
        }
    finally:
        if old is not None and memdc:
            gdi32.SelectObject(memdc, old)
        if bmp is not None:
            gdi32.DeleteObject(bmp)
        if memdc is not None:
            gdi32.DeleteDC(memdc)
        if srcdc is not None:
            gdi32.DeleteDC(srcdc)
        user32.ReleaseDC(hdesk, hdc)


def _pack_stats(samples, min_n=20):
    """采样点列表 [(L*, Y, V)] → 统计字典；点太少返回 None。"""
    n = len(samples)
    if n < min_n:
        return None
    mean_l = sum(p[0] for p in samples) / n
    mean_v = sum(p[2] for p in samples) / n / 255.0 * 100.0
    samples.sort()
    i10 = int((n - 1) * 0.1)
    i90 = int((n - 1) * 0.9)
    i03 = int((n - 1) * 0.03)
    i97 = int((n - 1) * 0.97)
    return {
        "light": lightness_score(mean_l, mean_v),
        "dark": sum(1 for p in samples if p[0] < 35.0) / n,
        "bright": sum(1 for p in samples if p[0] > 70.0) / n,
        "spread": samples[i90][0] - samples[i10][0],
        "y_lo": samples[i03][1],   # 暗端像素的线性亮度（3 分位，避开描边抗锯齿）
        "y_hi": samples[i97][1],   # 亮端像素的线性亮度
        "n": n,
    }


def grab_band_stats(x, y, w, h, mask, split_y, step=2):
    """抓窗口整块（连自己画的字一起），按 mask 剔掉字形/描边占的像素，
    再把剩下真正的背景像素分上下两段统计（时间带 / 日期带）。

    mask: 长度 w*h 的字节序列，非 0 = 这个像素被字占了，跳过。
    split_y: 相对窗口顶部的分界线，行号 < split_y 算上段，其余算下段。
    返回 (上段统计, 下段统计)，样本不足的段为 None。
    """
    hdesk = user32.GetDesktopWindow()
    hdc = user32.GetWindowDC(hdesk)
    if not hdc:
        return None, None
    srcdc = memdc = bmp = old = None
    try:
        srcdc = gdi32.CreateCompatibleDC(hdc)
        memdc = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
        if not (srcdc and memdc and bmp):
            return None, None
        old = gdi32.SelectObject(memdc, bmp)
        if not gdi32.BitBlt(memdc, 0, 0, w, h, hdc, x, y, SRCCOPY):
            return None, None

        bi = BITMAPINFO()
        bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.bmiHeader.biWidth = w
        bi.bmiHeader.biHeight = h          # 正数 = bottom-up
        bi.bmiHeader.biPlanes = 1
        bi.bmiHeader.biBitCount = 32
        bi.bmiHeader.biCompression = 0

        stride = ((w * 32 + 31) // 32) * 4
        size = stride * h
        buf = (ctypes.c_ubyte * size)()
        got = gdi32.GetDIBits(memdc, bmp, 0, h, buf,
                              ctypes.byref(bi), DIB_RGB_COLORS)
        if got <= 0:
            return None, None

        top, bot = [], []
        lut = _SRGB_TO_LINEAR
        for row in range(h):
            yy = h - 1 - row          # DIB 是倒的，换回从上往下
            base = row * stride
            band = top if yy < split_y else bot
            mb = yy * w
            for xx in range(0, w, step):
                if mask is not None and mask[mb + xx]:
                    continue
                i = base + xx * 4
                b, g, r = buf[i], buf[i + 1], buf[i + 2]
                yv = 0.2126 * lut[r] + 0.7152 * lut[g] + 0.0722 * lut[b]
                band.append((linear_to_L(yv), yv, max(r, g, b)))
        return _pack_stats(top), _pack_stats(bot)
    finally:
        if old is not None and memdc:
            gdi32.SelectObject(memdc, old)
        if bmp is not None:
            gdi32.DeleteObject(bmp)
        if memdc is not None:
            gdi32.DeleteDC(memdc)
        if srcdc is not None:
            gdi32.DeleteDC(srcdc)
        user32.ReleaseDC(hdesk, hdc)


def grab_window(x, y, w, h, mask=None, step=2):
    """抓窗口整块，按 mask 剔掉字形/描边占的像素，返回剩下的采样点。

    每个点 (xx, yy, L*, Y, V, r, g, b)，坐标是窗口内相对坐标（yy 从上往下）。
    后续按字符分桶、算纹理密度、主色相都在 Python 侧做。
    """
    hdesk = user32.GetDesktopWindow()
    hdc = user32.GetWindowDC(hdesk)
    if not hdc:
        return None
    srcdc = memdc = bmp = old = None
    try:
        srcdc = gdi32.CreateCompatibleDC(hdc)
        memdc = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
        if not (srcdc and memdc and bmp):
            return None
        old = gdi32.SelectObject(memdc, bmp)
        if not gdi32.BitBlt(memdc, 0, 0, w, h, hdc, x, y, SRCCOPY):
            return None

        bi = BITMAPINFO()
        bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.bmiHeader.biWidth = w
        bi.bmiHeader.biHeight = h
        bi.bmiHeader.biPlanes = 1
        bi.bmiHeader.biBitCount = 32
        bi.bmiHeader.biCompression = 0

        stride = ((w * 32 + 31) // 32) * 4
        size = stride * h
        buf = (ctypes.c_ubyte * size)()
        got = gdi32.GetDIBits(memdc, bmp, 0, h, buf,
                              ctypes.byref(bi), DIB_RGB_COLORS)
        if got <= 0:
            return None

        pts = []
        lut = _SRGB_TO_LINEAR
        append = pts.append
        for row in range(h):
            yy = h - 1 - row
            base = row * stride
            mb = yy * w
            for xx in range(0, w, step):
                if mask is not None and mask[mb + xx]:
                    continue
                i = base + xx * 4
                b, g, r = buf[i], buf[i + 1], buf[i + 2]
                yv = 0.2126 * lut[r] + 0.7152 * lut[g] + 0.0722 * lut[b]
                append((xx, yy, linear_to_L(yv), yv, max(r, g, b), r, g, b))
        return pts
    finally:
        if old is not None and memdc:
            gdi32.SelectObject(memdc, old)
        if bmp is not None:
            gdi32.DeleteObject(bmp)
        if memdc is not None:
            gdi32.DeleteDC(memdc)
        if srcdc is not None:
            gdi32.DeleteDC(srcdc)
        user32.ReleaseDC(hdesk, hdc)
