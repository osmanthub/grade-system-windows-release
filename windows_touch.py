"""Single-finger Win32 pan gestures on the Tk controls of this app only."""
from __future__ import annotations

from collections import deque
import ctypes as ct
from ctypes import wintypes as wt

WM_GESTURE = 0x0119
WM_MOUSEHWHEEL = 0x020E
WM_NCDESTROY = 0x0082
GID_PAN = 4
GF_BEGIN, GF_END = 1, 4
GC_PAN, VERTICAL, HORIZONTAL, INERTIA = 1, 2, 4, 16


class GestureConfig(ct.Structure):
    _fields_ = [('id', wt.DWORD), ('want', wt.DWORD), ('block', wt.DWORD)]


class GestureInfo(ct.Structure):
    _fields_ = [('size', wt.UINT), ('flags', wt.DWORD), ('id', wt.DWORD),
                ('target', wt.HWND), ('x', ct.c_short), ('y', ct.c_short),
                ('instance', wt.DWORD), ('sequence', wt.DWORD),
                ('arguments', ct.c_ulonglong), ('extra', wt.UINT)]


def _api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.argtypes = args
    fn.restype = result
    return fn


class WindowsPan:
    """Use the OS gesture recognizer. Let taps and non-pan messages reach Tk."""
    def __init__(self, deliver, horizontal):
        self.horizontal = horizontal
        self.deliver = deliver
        self.widgets = {}
        self.pending = deque()
        user = ct.WinDLL('user32', use_last_error=True)
        controls = ct.WinDLL('comctl32', use_last_error=True)
        message = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
        proc = ct.WINFUNCTYPE(ct.c_ssize_t, *message, ct.c_size_t, ct.c_size_t)
        self._proc = proc(self._window_proc)  # keep callback alive for every HWND
        self._install = _api(controls, 'SetWindowSubclass', wt.BOOL, wt.HWND, proc, ct.c_size_t, ct.c_size_t)
        self._remove = _api(controls, 'RemoveWindowSubclass', wt.BOOL, wt.HWND, proc, ct.c_size_t)
        self._next = _api(controls, 'DefSubclassProc', ct.c_ssize_t, *message)
        self._configure = _api(user, 'SetGestureConfig', wt.BOOL, wt.HWND, wt.DWORD,
                               wt.UINT, ct.POINTER(GestureConfig), wt.UINT)
        self._read = _api(user, 'GetGestureInfo', wt.BOOL, wt.HANDLE, ct.POINTER(GestureInfo))
        self._close = _api(user, 'CloseGestureInfoHandle', wt.BOOL, wt.HANDLE)

    def attach(self, widget):
        hwnd = widget.winfo_id()
        if hwnd in self.widgets:
            return
        config = GestureConfig(GID_PAN, GC_PAN | VERTICAL | HORIZONTAL, INERTIA)
        if self._configure(hwnd, 0, 1, ct.byref(config), ct.sizeof(config)):
            if self._install(hwnd, self._proc, 1, 0):
                self.widgets[hwnd] = widget

    def drain(self):
        """Only the Tk event loop may call Tk, including scheduling timers."""
        while self.pending:
            action, widget, *args = self.pending.popleft()
            action(widget, *args)

    def _window_proc(self, hwnd, msg, wparam, lparam, ident, data):
        # Never call Tcl/Tk here, not even after(0). Windows can deliver this
        # callback while _tkinter has temporarily released its thread state.
        if msg == WM_NCDESTROY:
            self.widgets.pop(hwnd, None)
            self._remove(hwnd, self._proc, ident)
        elif msg == WM_MOUSEHWHEEL and hwnd in self.widgets:
            widget = self.widgets[hwnd]
            # Signed words are needed for monitors left of the primary display.
            x, y = ct.c_short(lparam).value, ct.c_short(lparam >> 16).value
            delta = ct.c_short(wparam >> 16).value
            self.pending.append((self.horizontal, widget, x, y, delta))
            return 0
        elif msg == WM_GESTURE and hwnd in self.widgets:
            info = GestureInfo(size=ct.sizeof(GestureInfo))
            if self._read(lparam, ct.byref(info)) and info.id == GID_PAN:
                widget = self.widgets[hwnd]
                try:
                    self.pending.append((self.deliver, widget, info.x, info.y,
                                         bool(info.flags & GF_BEGIN), bool(info.flags & GF_END)))
                finally:
                    self._close(lparam)
                return 0
        # DefSubclassProc owns the gesture handle for every unhandled message,
        # including the generic GID_BEGIN and GID_END notifications.
        return self._next(hwnd, msg, wparam, lparam)
