"""Check the empty, freshly installed copy on the disposable Windows build runner."""
import ctypes as ct
from ctypes import wintypes as wt
import os
import sys
import time


def verify(hwnd, pid):
    user = ct.WinDLL('user32', use_last_error=True)
    def api(name, result, *args):
        f = getattr(user, name)
        f.restype = result
        f.argtypes = args
        return f
    owner = api('GetWindowThreadProcessId', wt.DWORD, wt.HWND, ct.POINTER(wt.DWORD))
    title = api('GetWindowTextW', ct.c_int, wt.HWND, wt.LPWSTR, ct.c_int)
    rect = api('GetWindowRect', wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
    visible = api('IsWindowVisible', wt.BOOL, wt.HWND)
    send = api('SendMessageW', ct.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    enumproc = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    children = api('EnumChildWindows', wt.BOOL, wt.HWND, enumproc, wt.LPARAM)
    proc = wt.DWORD()
    owner(hwnd, ct.byref(proc))
    label = ct.create_unicode_buffer(256)
    title(hwnd, label, len(label))
    assert proc.value == pid and '学生一体化成绩系统' in label.value and '审核版' in label.value
    def bounds(handle):
        r = wt.RECT()
        assert rect(handle, ct.byref(r))
        return r.left, r.top, r.right, r.bottom
    def snapshot():
        result = {}
        @enumproc
        def record(child, unused):
            if visible(child):
                result[child] = bounds(child)
            return True
        children(hwnd, record, 0)
        return result
    # Resize this app only. The first tab is the long course settings page.
    move = api('MoveWindow', wt.BOOL, wt.HWND, *([ct.c_int]*4), wt.BOOL)
    assert move(hwnd, 10, 10, 1180, 755, True)
    time.sleep(.8)
    before = snapshot()
    left, top, right, bottom = bounds(hwnd)
    x, y = (left+right)//2, (top+bottom)//2
    hits = [h for h,(a,b,c,d) in before.items() if a <= x < c and b <= y < d]
    assert hits, 'No visible settings controls at the test point'
    target = min(hits, key=lambda h:(before[h][2]-before[h][0])*(before[h][3]-before[h][1]))
    def wheel(delta):
        send(target, 0x020A, (delta & 0xffff) << 16, (y << 16) | x)
        time.sleep(.25)
        return snapshot()
    moved = wheel(-120)
    offsets = {h:r[1]-moved[h][1] for h,r in before.items()
               if h in moved and moved[h][1] < r[1]}
    assert offsets, 'Installed window did not move on WM_MOUSEWHEEL'
    restored = wheel(120)
    assert any(h in restored and restored[h][1] == before[h][1] for h in offsets)
    print('Installed Windows wheel: settings moved down and back, displacement',max(offsets.values()),'px')


if __name__ == '__main__':
    assert os.environ.get('GITHUB_ACTIONS') == 'true'
    verify(int(sys.argv[1]), int(sys.argv[2]))
