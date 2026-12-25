"""The few Windows calls Friday needs: the hold-to-talk key, window focus, key taps and the clipboard."""
import ctypes
import threading
import time
from ctypes import wintypes as w

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

ENTER, BACKSPACE, CTRL = 0x0D, 0x08, 0x11
MODIFIERS = {"alt": (0x1, (0x12,)), "ctrl": (0x2, (0x11,)), "shift": (0x4, (0x10,)), "win": (0x8, (0x5B, 0x5C))}
NOREPEAT, WM_HOTKEY = 0x4000, 0x0312

for name, result, args in (
    ("RegisterHotKey", w.BOOL, (w.HWND, ctypes.c_int, w.UINT, w.UINT)), ("GetMessageW", w.BOOL, (ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)),
    ("GetAsyncKeyState", ctypes.c_short, (ctypes.c_int,)), ("GetForegroundWindow", w.HWND, ()), ("SetForegroundWindow", w.BOOL, (w.HWND,)),
    ("IsIconic", w.BOOL, (w.HWND,)), ("IsWindowVisible", w.BOOL, (w.HWND,)), ("ShowWindow", w.BOOL, (w.HWND, ctypes.c_int)),
    ("GetWindowTextW", ctypes.c_int, (w.HWND, w.LPWSTR, ctypes.c_int)), ("GetWindowThreadProcessId", w.DWORD, (w.HWND, ctypes.POINTER(w.DWORD))),
    ("AttachThreadInput", w.BOOL, (w.DWORD, w.DWORD, w.BOOL)), ("BringWindowToTop", w.BOOL, (w.HWND,)),
    ("EnumChildWindows", w.BOOL, (w.HWND, ctypes.c_void_p, w.LPARAM)), ("GetClassNameW", ctypes.c_int, (w.HWND, w.LPWSTR, ctypes.c_int)),
    ("SendMessageTimeoutW", w.LPARAM, (w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.c_void_p)),
    ("OpenClipboard", w.BOOL, (w.HWND,)), ("CloseClipboard", w.BOOL, ()), ("EmptyClipboard", w.BOOL, ()),
    ("GetClipboardData", w.HANDLE, (w.UINT,)), ("SetClipboardData", w.HANDLE, (w.UINT, w.HANDLE)),
    ("SetWindowPos", w.BOOL, (w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT)),
):
    getattr(user32, name).restype, getattr(user32, name).argtypes = result, args
for name, result, args in (
    ("OpenProcess", w.HANDLE, (w.DWORD, w.BOOL, w.DWORD)), ("CloseHandle", w.BOOL, (w.HANDLE,)),
    ("QueryFullProcessImageNameW", w.BOOL, (w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))),
    ("GlobalAlloc", w.HGLOBAL, (w.UINT, ctypes.c_size_t)), ("GlobalLock", ctypes.c_void_p, (w.HGLOBAL,)), ("GlobalUnlock", w.BOOL, (w.HGLOBAL,)),
):
    getattr(kernel32, name).restype, getattr(kernel32, name).argtypes = result, args


# ---- hold to talk ----------------------------------------------------------

def parse(hotkey: str) -> tuple[list[str], int]:
    *mods, key = [part.strip().lower() for part in hotkey.split("+")]
    if key == "space":
        code = 0x20
    elif len(key) == 1 and key.isalnum():
        code = ord(key.upper())
    elif key[0] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        code = 0x6F + int(key[1:])
    else:
        raise ValueError(f"Unknown key in hotkey: {key}")
    if any(m not in MODIFIERS for m in mods):
        raise ValueError(f"Unknown modifier in hotkey: {hotkey}")
    return mods, code


def down(code: int) -> bool:
    return bool(user32.GetAsyncKeyState(code) & 0x8000)


class HoldKey(threading.Thread):
    """Calls press and release around a held shortcut, whichever app is in front."""

    def __init__(self, hotkey: str, press, release, failed):
        super().__init__(daemon=True)
        self.mods, self.code = parse(hotkey)
        self.press, self.release, self.failed = press, release, failed

    def held(self) -> bool:
        return down(self.code) and all(any(down(c) for c in MODIFIERS[m][1]) for m in self.mods)

    def run(self):
        flags = NOREPEAT
        for m in self.mods:
            flags |= MODIFIERS[m][0]
        if not user32.RegisterHotKey(None, 1, flags, self.code):
            self.failed()
            return
        message = w.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY:
                self.press()
                while self.held():
                    time.sleep(.015)
                self.release()


# ---- windows ---------------------------------------------------------------

def foreground():
    return user32.GetForegroundWindow()


def windows() -> list:
    """Visible top-level windows, front to back."""
    found = []
    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(window, _):
        if user32.IsWindowVisible(window):
            found.append(window)
        return True
    user32.EnumWindows(each, 0)
    return found


def describe(window) -> tuple[str, str]:
    """A window's title and its program's file name in lower case."""
    title = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(window, title, 512)
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    exe = ""
    if process := kernel32.OpenProcess(0x1000, False, pid):
        path, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
            exe = path.value.rsplit("\\", 1)[-1].lower()
        kernel32.CloseHandle(process)
    return title.value, exe


def focus(window) -> bool:
    """Bring a window to the front, and say whether it really got there."""
    if foreground() == window:
        return True
    if user32.IsIconic(window):
        user32.ShowWindow(window, 9)
    here = kernel32.GetCurrentThreadId()
    front = user32.GetWindowThreadProcessId(foreground(), None)
    joined = front and front != here and user32.AttachThreadInput(here, front, True)
    user32.BringWindowToTop(window)
    user32.SetForegroundWindow(window)
    if joined:
        user32.AttachThreadInput(here, front, False)
    time.sleep(.2)
    return foreground() == window


def ask_for_page(window):
    """Browsers describe a page to other programs only once one asks, which is what this message does."""
    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(child, _):
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(child, name, 64)
        if name.value == "Chrome_RenderWidgetHostHWND":
            user32.SendMessageTimeoutW(child, 0x3D, 0, 1, 2, 1000, None)
        return True
    user32.EnumChildWindows(window, ctypes.cast(each, ctypes.c_void_p), 0)


def float_on_top(window: int, on: bool):
    # -1 is "always on top", -2 is normal. Flags: keep size and place, don't take focus.
    user32.SetWindowPos(window, w.HWND(-1 if on else -2), 0, 0, 0, 0, 0x1 | 0x2 | 0x10)


# ---- keys and clipboard ------------------------------------------------------

def wait_released(limit: float = 3):
    """Wait until you let go of the shortcut, so it doesn't mix with the keys sent next."""
    end = time.monotonic() + limit
    while time.monotonic() < end and any(down(c) for _, codes in MODIFIERS.values() for c in codes):
        time.sleep(.02)


def tap(key: int, *held: int):
    for code in held:
        user32.keybd_event(code, 0, 0, 0)
    user32.keybd_event(key, 0, 0, 0)
    time.sleep(.03)
    user32.keybd_event(key, 0, 2, 0)
    for code in held:
        user32.keybd_event(code, 0, 2, 0)
    time.sleep(.05)


def _open_clipboard() -> bool:
    for _ in range(20):
        if user32.OpenClipboard(None):
            return True
        time.sleep(.02)
    return False


def clipboard() -> str:
    if not _open_clipboard():
        return ""
    try:
        handle = user32.GetClipboardData(13)
        if not handle or not (address := kernel32.GlobalLock(handle)):
            return ""
        try:
            return ctypes.wstring_at(address)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def set_clipboard(text: str):
    if not _open_clipboard():
        return
    try:
        user32.EmptyClipboard()
        if text:
            data = ctypes.create_unicode_buffer(text)
            handle = kernel32.GlobalAlloc(0x2, ctypes.sizeof(data))
            address = kernel32.GlobalLock(handle)
            ctypes.memmove(address, data, ctypes.sizeof(data))
            kernel32.GlobalUnlock(handle)
            user32.SetClipboardData(13, handle)
    finally:
        user32.CloseClipboard()
