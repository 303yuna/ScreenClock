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


def grab_luma(x, y, w, h, step=5):
    """抓屏幕一块算平均亮度。返回 0-255，失败返回 None。

    win32ui 版本每 4*5 字节采一个点（BGRA 里每 5 像素取 1），
    这里同样按 32bpp DIB 取样，行为一致，但不碰 mfc140u.dll。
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

        total = 0
        n = 0
        for i in range(0, size - 2, 4 * step):
            b, g, r = buf[i], buf[i + 1], buf[i + 2]
            total += (r * 299 + g * 587 + b * 114) // 1000
            n += 1
        return total / max(n, 1)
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
