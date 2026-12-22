"""Two-click window picker. Hooks exist only while the picker is active."""

import ctypes as ct
import os

import win32api
import win32con as wc
import win32gui as wg
import win32process

from . import native


def cancels_selection(key, flags):
    return key in (wc.VK_ESCAPE, wc.VK_LWIN, wc.VK_RWIN) or (key == wc.VK_TAB and bool(flags & 0x20))


def target_at(point):
    hwnd = wg.WindowFromPoint(point)
    hwnd = native.get_ancestor(hwnd, 2) if hwnd else None  # GA_ROOT, not the owner.
    if not hwnd or hwnd in (wg.GetDesktopWindow(), native.get_shell_window()):
        return None
    if win32process.GetWindowThreadProcessId(hwnd)[1] == os.getpid():
        return None
    if wg.GetClassName(hwnd) in ('Progman', 'WorkerW', 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd'):
        return None
    return hwnd


class Outline:
    """Four non-activating, click-through windows; never paint on other apps."""

    def __init__(self):
        self.windows = []

    def show(self, hwnd):
        if not hwnd:
            self.hide()
            return
        while len(self.windows) < 4:
            handle = wg.CreateWindowEx(wc.WS_EX_TOOLWINDOW | wc.WS_EX_NOACTIVATE |
                                       wc.WS_EX_TRANSPARENT | wc.WS_EX_LAYERED,
                                       'Static', '', wc.WS_POPUP | wc.SS_WHITERECT,
                                       0, 0, 1, 1, 0, 0, 0, None)
            self.windows.append(handle)
            wg.SetLayeredWindowAttributes(handle, 0, 210, wc.LWA_ALPHA)
        l, t, r, b = wg.GetWindowRect(hwnd)
        rectangles = [(l, t, r-l, 3), (l, b-3, r-l, 3), (l, t, 3, b-t), (r-3, t, 3, b-t)]
        for handle, (x, y, width, height) in zip(self.windows, rectangles):
            wg.SetWindowPos(handle, wc.HWND_TOPMOST, x, y, max(1, width), max(1, height),
                            wc.SWP_NOACTIVATE | wc.SWP_SHOWWINDOW)

    def hide(self):
        for handle in self.windows:
            wg.ShowWindow(handle, wc.SW_HIDE)

    def close(self):
        for handle in self.windows:
            wg.DestroyWindow(handle)
        self.windows.clear()


class WindowPicker:
    def __init__(self):
        self.mouse_hook = None
        self.keyboard_hook = None
        self.mouse_callback = native.HOOKPROC(self._mouse)
        self.keyboard_callback = native.HOOKPROC(self._keyboard)
        self.outline = Outline()
        self.active = False
        self.cancelled = False
        self.clicked = False
        self.done = False
        self.selected = None
        self.error = None

    def start(self):
        if self.active:
            return
        self.cancelled = self.clicked = self.done = False
        self.selected = self.error = None
        self.active = True
        try:
            module = native.get_module(None)
            self.mouse_hook = native.set_hook(14, self.mouse_callback, module, 0)
            if not self.mouse_hook:
                raise ct.WinError(ct.get_last_error())
            self.keyboard_hook = native.set_hook(13, self.keyboard_callback, module, 0)
            if not self.keyboard_hook:
                raise ct.WinError(ct.get_last_error())
        except OSError:
            self.stop()
            raise

    def _mouse(self, code, message, address):
        if code >= 0 and self.active and not self.cancelled:
            try:
                if message == wc.WM_LBUTTONDOWN:
                    point = ct.cast(address, ct.POINTER(native.MouseInfo)).contents.pt
                    self.selected = target_at((point.x, point.y))
                    self.clicked = True
                    return 1
                if message == wc.WM_LBUTTONUP and self.clicked:
                    self.done = True
                    return 1
            except (OSError, wg.error, ValueError) as exc:
                self.error = exc
                self.cancelled = True
        return native.next_hook(None, code, message, address)

    def _keyboard(self, code, message, address):
        if code >= 0 and message in (wc.WM_KEYDOWN, wc.WM_SYSKEYDOWN):
            event = ct.cast(address, ct.POINTER(native.KeyboardInfo)).contents
            if cancels_selection(event.vkCode, event.flags):
                self.cancelled = True
        # Alt+Tab and Win retain their ordinary Windows behavior.
        return native.next_hook(None, code, message, address)

    def poll(self):
        if not self.active:
            return None
        wg.PumpWaitingMessages()
        if self.cancelled or self.done:
            result = None if self.cancelled else self.selected
            error = self.error
            self.stop()
            if error:
                raise error
            return ('selected', result) if result else ('cancelled', None)
        try:
            self.outline.show(target_at(win32api.GetCursorPos()))
        except (wg.error, ValueError):
            self.outline.hide()  # The hovered window may have closed.
        return None

    def stop(self):
        self.active = False
        errors = []
        for attribute in ('mouse_hook', 'keyboard_hook'):
            handle = getattr(self, attribute)
            if handle and not native.unhook(handle):
                errors.append(ct.WinError(ct.get_last_error()))
            else:
                setattr(self, attribute, None)
        self.outline.close()
        if errors:
            raise errors[0]
