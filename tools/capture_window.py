"""Capture the top-level window owned by a specific PID.

EnumWindows returns matches in Z-order and a title-based search keeps the last
hit, so a stale window with the same title (e.g. a dev instance) can win. Matching
on GetWindowThreadProcessId against a known PID removes that ambiguity.
"""

import ctypes
import sys
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]

SW_RESTORE = 9


def find_windows(pid):
    found = []

    def cb(hwnd, _lparam):
        proc = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc))
        if proc.value == pid and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buf, 512)
            found.append((hwnd, buf.value))
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return found


def main():
    pid = int(sys.argv[1])
    out = sys.argv[2]
    windows = find_windows(pid)
    if not windows:
        print("NO_WINDOW pid=%d" % pid)
        return 1
    for hwnd, title in windows:
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        print("hwnd=%d title=%r rect=(%d,%d)-(%d,%d) iconic=%d" % (
            hwnd, title, rect.left, rect.top, rect.right, rect.bottom,
            user32.IsIconic(hwnd)))

    hwnd, title = max(windows, key=lambda w: (w[1] != "",))
    was_minimized = bool(user32.IsIconic(hwnd))
    if was_minimized:
        user32.ShowWindow(hwnd, SW_RESTORE)
    # WebView2 renders in a child surface PrintWindow cannot see, so capture
    # the screen instead - with the window forced topmost so nothing overlaps.
    HWND_TOPMOST = wintypes.HWND(-1)
    HWND_NOTOPMOST = wintypes.HWND(-2)
    SWP_NOMOVE = 0x2
    SWP_NOSIZE = 0x1
    SWP_SHOWWINDOW = 0x40
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
    user32.SetForegroundWindow(hwnd)
    ctypes.windll.kernel32.Sleep(3000 if was_minimized else 1500)

    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    box = (rect.left, rect.top, rect.right, rect.bottom)
    if box[2] <= box[0] or box[3] <= box[1]:
        print("BAD_RECT", box)
        return 1
    from PIL import ImageGrab
    img = ImageGrab.grab(bbox=box, all_screens=True)
    user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
    img.save(out)
    print("SAVED hwnd=%d title=%r box=%s size=%s -> %s" % (
        hwnd, title, box, img.size, out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
