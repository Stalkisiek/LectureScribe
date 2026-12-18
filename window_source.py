"""Capture a single HWND via Windows Graphics Capture. No desktop fallback."""
import ctypes as ct
from ctypes import wintypes as wt
from dataclasses import dataclass
import os
from pathlib import Path
import time

from PySide6.QtGui import QImage

user = ct.WinDLL("user32", use_last_error=True)
kernel = ct.WinDLL("kernel32", use_last_error=True)
dwm = ct.WinDLL("dwmapi")
ENUM = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user.EnumWindows.argtypes = [ENUM, wt.LPARAM]
user.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
user.GetWindowThreadProcessId.argtypes = [wt.HWND, ct.POINTER(wt.DWORD)]
for fn in (user.IsWindowVisible, user.IsIconic, user.IsWindow):
    fn.argtypes = [wt.HWND]
dwm.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, wt.LPVOID, wt.DWORD]
kernel.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel.OpenProcess.restype = wt.HANDLE
kernel.CloseHandle.argtypes = [wt.HANDLE]
kernel.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD)]


def owner(hwnd):
    pid = wt.DWORD()
    user.GetWindowThreadProcessId(hwnd, ct.byref(pid))
    return pid.value


def app_name(pid):
    process = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return ""
    try:
        path = ct.create_unicode_buffer(1024)
        length = wt.DWORD(len(path))
        if kernel.QueryFullProcessImageNameW(process, 0, path, ct.byref(length)):
            return Path(path.value).stem
        return ""
    finally:
        kernel.CloseHandle(process)


@dataclass(frozen=True)
class Target:
    hwnd: int
    pid: int
    title: str

    def valid(self):
        return bool(self.hwnd and user.IsWindow(self.hwnd) and owner(self.hwnd) == self.pid)


def windows():
    result = []

    @ENUM
    def visit(hwnd, _):
        if not user.IsWindowVisible(hwnd):
            return True
        pid = owner(hwnd)
        if not pid or pid == os.getpid():
            return True
        title = ct.create_unicode_buffer(1024)
        if not user.GetWindowTextW(hwnd, title, len(title)) or not title.value.strip():
            return True
        cloaked = wt.DWORD()
        dwm.DwmGetWindowAttribute(hwnd, 14, ct.byref(cloaked), ct.sizeof(cloaked))
        if cloaked.value or title.value == "Program Manager":
            return True
        name = app_name(pid)
        label = f"{name}  ·  {title.value}" if name else title.value
        result.append(Target(hwnd, pid, label))
        return True

    user.EnumWindows(visit, 0)
    return result


class WindowSource:
    def __init__(self, target):
        from windows_capture import WindowsCapture
        self.target = target
        self.latest = None
        self.control = None
        self.closed = False
        self.started = time.monotonic()
        if not target.valid():
            raise RuntimeError("Okno zostało zamknięte. Wybierz je ponownie.")
        if user.IsIconic(target.hwnd):
            raise RuntimeError("Przywróć okno z paska zadań i wybierz je ponownie.")
        capture = WindowsCapture(window_hwnd=target.hwnd, cursor_capture=True)
        capture.frame_handler = self._frame
        capture.closed_handler = self._closed
        self.control = capture.start_free_threaded()

    def _frame(self, frame, control):
        if self.closed or frame.width < 2 or frame.height < 2:
            return
        # A static window may emit just one update. Keep the latest even in a burst.
        pixels = frame.frame_buffer.copy()
        self.latest = QImage(pixels.data, frame.width, frame.height, frame.width * 4,
                             QImage.Format.Format_RGB32)

    def _closed(self):
        self.closed = True
        self.latest = None

    def read(self):
        if self.closed or not self.target.valid() or self.control.is_finished():
            raise RuntimeError("Okno zamknięte lub niedostępne.")
        if user.IsIconic(self.target.hwnd) or not user.IsWindowVisible(self.target.hwnd):
            return None, "Przywróć okno aplikacji"
        frame = self.latest
        if frame is None:
            if time.monotonic() - self.started > 6:
                raise RuntimeError("Brak obrazu. Sprawdź uprawnienia lub wybierz inne okno.")
            return None, "Łączenie z oknem…"
        return frame, ""

    def close(self):
        self.closed = True
        self.latest = None
        control, self.control = self.control, None
        if control and not control.is_finished():
            control.stop()
