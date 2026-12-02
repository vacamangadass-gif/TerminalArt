"""Monitor geometry and native drag sizing for Tk windows on Windows."""

import ctypes
from ctypes import wintypes

from gui.window_geometry import Rect, Size, lock_video_rect

_user = ctypes.WinDLL("user32", use_last_error=True)
_controls = ctypes.WinDLL("comctl32", use_last_error=True)
_WM_SIZING = 0x0214
_WM_NCDESTROY = 0x0082
_SUBCLASS_ID = 1
_MONITOR_DEFAULTTONEAREST = 2
_SM_CXMINTRACK = 34
_SM_CYMINTRACK = 35


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


_user.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
_user.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
_user.MonitorFromPoint.restype = wintypes.HMONITOR
_user.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
_user.MonitorFromWindow.restype = wintypes.HMONITOR
_user.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo))
_user.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
_user.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
_user.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, wintypes.UINT)
_user.GetSystemMetrics.argtypes = (ctypes.c_int,)

_SUBCLASS_PROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    ctypes.c_size_t, ctypes.c_size_t,
)
_controls.SetWindowSubclass.argtypes = (wintypes.HWND, _SUBCLASS_PROC,
                                        ctypes.c_size_t, ctypes.c_size_t)
_controls.RemoveWindowSubclass.argtypes = (wintypes.HWND, _SUBCLASS_PROC, ctypes.c_size_t)
_controls.DefSubclassProc.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_controls.DefSubclassProc.restype = ctypes.c_ssize_t


def monitor_work_area(window: int) -> Rect | None:
    pointer = wintypes.POINT()
    if _user.GetCursorPos(ctypes.byref(pointer)):
        monitor = _user.MonitorFromPoint(pointer, _MONITOR_DEFAULTTONEAREST)
    else:
        monitor = _user.MonitorFromWindow(window, _MONITOR_DEFAULTTONEAREST)
    info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    if _user.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return info.work.left, info.work.top, info.work.right, info.work.bottom
    return None


def window_frame_size(window: int) -> Size:
    outer, client = wintypes.RECT(), wintypes.RECT()
    if (_user.GetWindowRect(window, ctypes.byref(outer))
            and _user.GetClientRect(window, ctypes.byref(client))):
        return (max(0, outer.right - outer.left - client.right),
                max(0, outer.bottom - outer.top - client.bottom))
    return 0, 0


def move_window(window: int, left: int, top: int):
    # Preserve size, stacking order, and focus while placing the hidden window.
    _user.SetWindowPos(window, None, left, top, 0, 0, 0x0001 | 0x0004 | 0x0010)


class WindowsAspectLock:
    def __init__(self, source: Size, toolbar_height: int):
        self._source = source
        self._toolbar_height = toolbar_height
        self._window = None
        self._callback = _SUBCLASS_PROC(self._on_message)

    def attach(self, window: int):
        if window != self._window:
            self.detach()
            if _controls.SetWindowSubclass(window, self._callback, _SUBCLASS_ID, 0):
                self._window = window

    def detach(self):
        if self._window is not None:
            _controls.RemoveWindowSubclass(self._window, self._callback, _SUBCLASS_ID)
            self._window = None

    def _on_message(self, window, message, wparam, lparam, _subclass, _ref):
        if message == _WM_SIZING and lparam and 1 <= wparam <= 8:
            rect = wintypes.RECT.from_address(lparam)
            frame_w, frame_h = window_frame_size(window)
            chrome = (frame_w, frame_h + self._toolbar_height)
            minimum = (max(1, _user.GetSystemMetrics(_SM_CXMINTRACK) - chrome[0]),
                       max(1, _user.GetSystemMetrics(_SM_CYMINTRACK) - chrome[1]))
            rect.left, rect.top, rect.right, rect.bottom = lock_video_rect(
                (rect.left, rect.top, rect.right, rect.bottom), wparam, self._source, chrome, minimum,
            )
            return 1
        if message == _WM_NCDESTROY and window == self._window:
            self.detach()
        return _controls.DefSubclassProc(window, message, wparam, lparam)
