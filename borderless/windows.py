"""Window identity, mutation and session-scoped restoration."""

import ctypes
import os
from dataclasses import dataclass
from uuid import uuid4
from pathlib import PureWindowsPath
from functools import lru_cache

import win32api
import win32con as wc
import win32gui as wg
import win32process

from . import native
from .presets import Geometry
from .strings import text


@dataclass(frozen=True)
class WindowRef:
    hwnd: int
    pid: int
    thread: int
    class_name: str
    title: str
    process: str = ''

    @property
    def label(self):
        return f'{self.title or text("system.no_title")} · {self.process or text("system.process")} · PID {self.pid} · {self.hwnd:#x}'

    @property
    def identity(self):
        return self.hwnd, self.pid, self.thread, self.class_name


@dataclass(frozen=True)
class Snapshot:
    ref: WindowRef
    style: int
    exstyle: int
    geometry: Geometry
    placement: tuple
    marker: int


@lru_cache(maxsize=256)
def process_name(pid):
    handle = native.open_process(0x1000, False, pid)
    if not handle:
        return text('system.process_unavailable')
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = ctypes.c_ulong(len(buffer))
        if native.query_process_name(handle, 0, buffer, ctypes.byref(size)):
            return PureWindowsPath(buffer.value).name
        return text('system.process_unavailable')
    finally:
        native.close_handle(handle)


def reference(hwnd):
    if not hwnd or not wg.IsWindow(hwnd):
        raise ValueError(text('error.closed'))
    thread, pid = win32process.GetWindowThreadProcessId(hwnd)
    return WindowRef(hwnd, pid, thread, wg.GetClassName(hwnd), wg.GetWindowText(hwnd), process_name(pid))


def geometry(hwnd):
    left, top, right, bottom = wg.GetWindowRect(hwnd)
    return Geometry(left, top, right - left, bottom - top)


def monitors():
    result = []
    for handle, _, _ in win32api.EnumDisplayMonitors():
        info = win32api.GetMonitorInfo(handle)
        l, t, r, b = info['Monitor']
        result.append((not bool(info['Flags'] & 1), l, t, Geometry(l, t, r-l, b-t)))
    return [item[3] for item in sorted(result, key=lambda item: item[:3])]


def desktop_geometry():
    return Geometry(*(win32api.GetSystemMetrics(index) for index in (76, 77, 78, 79)))


def list_windows():
    result = []

    def visit(hwnd, _):
        try:
            ref = reference(hwnd)
            if wg.IsWindowVisible(hwnd) and ref.title and ref.pid != os.getpid():
                result.append(ref)
        except (wg.error, ValueError):
            pass  # Windows can disappear while EnumWindows is running.

    wg.EnumWindows(visit, None)
    return sorted(result, key=lambda ref: (ref.title.casefold(), ref.hwnd))


def set_long(hwnd, index, value):
    wg.SetWindowLong(hwnd, index, ctypes.c_int32(value).value)


class WindowController:
    def __init__(self):
        self.snapshots = {}
        self.property_name = 'YOBA.' + uuid4().hex
        self.serial = 0

    def validate(self, ref):
        if reference(ref.hwnd).identity != ref.identity:
            raise ValueError(text('error.changed'))
        if ref.pid == os.getpid():
            raise ValueError(text('error.other_app'))

    def prune(self):
        for hwnd, snapshot in list(self.snapshots.items()):
            if not wg.IsWindow(hwnd) or native.get_property(hwnd, self.property_name) != snapshot.marker:
                del self.snapshots[hwnd]

    def capture(self, ref):
        self.validate(ref)
        self.prune()
        if ref.hwnd not in self.snapshots:
            hwnd = ref.hwnd
            self.serial += 1
            snapshot = Snapshot(ref, wg.GetWindowLong(hwnd, wc.GWL_STYLE) & 0xFFFFFFFF,
                                wg.GetWindowLong(hwnd, wc.GWL_EXSTYLE) & 0xFFFFFFFF,
                                geometry(hwnd), wg.GetWindowPlacement(hwnd), self.serial)
            if not native.set_property(hwnd, self.property_name, self.serial):
                raise ctypes.WinError(ctypes.get_last_error())
            self.snapshots[hwnd] = snapshot
        return self.snapshots[ref.hwnd]

    def apply(self, ref, preset):
        self.validate(ref)
        preset.geometry.validate(desktop_geometry())
        hwnd = ref.hwnd
        old_style = wg.GetWindowLong(hwnd, wc.GWL_STYLE) & 0xFFFFFFFF
        new_style = preset.style_for(old_style)
        self.capture(ref)
        # Set the normal rectangle first, then reapply the requested state bits.
        if old_style & (wc.WS_MINIMIZE | wc.WS_MAXIMIZE):
            wg.ShowWindow(hwnd, wc.SW_RESTORE)
        set_long(hwnd, wc.GWL_STYLE, new_style & ~(wc.WS_MINIMIZE | wc.WS_MAXIMIZE))
        wg.EnableWindow(hwnd, not bool(new_style & wc.WS_DISABLED))
        g = preset.geometry
        wg.SetWindowPos(hwnd, 0, g.x, g.y, g.width, g.height,
                        wc.SWP_FRAMECHANGED | wc.SWP_NOZORDER | wc.SWP_NOOWNERZORDER | wc.SWP_NOACTIVATE)
        if not new_style & wc.WS_VISIBLE:
            show = wc.SW_HIDE
        elif new_style & wc.WS_MINIMIZE:
            show = wc.SW_SHOWMINNOACTIVE
        elif new_style & wc.WS_MAXIMIZE:
            show = wc.SW_SHOWMAXIMIZED
        else:
            show = wc.SW_SHOWNOACTIVATE
        wg.ShowWindow(hwnd, show)
        return geometry(hwnd)

    def restore(self, ref):
        self.validate(ref)
        self.prune()
        snapshot = self.snapshots.get(ref.hwnd)
        if snapshot is None:
            raise ValueError(text('error.no_snapshot'))
        hwnd = ref.hwnd
        set_long(hwnd, wc.GWL_STYLE, snapshot.style)
        set_long(hwnd, wc.GWL_EXSTYLE, snapshot.exstyle)
        wg.EnableWindow(hwnd, not bool(snapshot.style & wc.WS_DISABLED))
        wg.SetWindowPlacement(hwnd, snapshot.placement)
        g = snapshot.geometry
        flags = wc.SWP_FRAMECHANGED | wc.SWP_NOZORDER | wc.SWP_NOOWNERZORDER | wc.SWP_NOACTIVATE
        if snapshot.style & (wc.WS_MINIMIZE | wc.WS_MAXIMIZE):
            flags |= wc.SWP_NOMOVE | wc.SWP_NOSIZE
        wg.SetWindowPos(hwnd, 0, g.x, g.y, g.width, g.height, flags)
        if not snapshot.style & wc.WS_VISIBLE:
            wg.ShowWindow(hwnd, wc.SW_HIDE)

    def close(self):
        self.prune()
        for hwnd in self.snapshots:
            native.remove_property(hwnd, self.property_name)
        self.snapshots.clear()
