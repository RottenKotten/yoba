"""Capture actual Tk/Win32 windows for design review, using only existing dependencies.

Run from the repository root: python -m tools.capture_ui --output artifacts/ui
The target belongs to this script; no other application's window is modified.
"""

import argparse
import ctypes
import struct
import tempfile
import zlib
from pathlib import Path
from unittest.mock import patch

import win32con as wc
import win32gui as wg
import win32ui

from borderless import native
from borderless.presets import PresetStore, Preset, Geometry
from borderless.presentation import MANUAL
from borderless.windows import reference
from borderless.widgets import Metrics


def screenshot(window, path):
    window.refresh()
    hwnd = native.get_ancestor(window.TKroot.winfo_id(), 2)
    left, top, right, bottom = wg.GetWindowRect(hwnd)
    width, height = right-left, bottom-top
    source = win32ui.CreateDCFromHandle(wg.GetWindowDC(hwnd))
    memory = source.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    bitmap.CreateCompatibleBitmap(source, width, height)
    old = memory.SelectObject(bitmap)
    try:
        print_window = native.bind(native.user32, 'PrintWindow', ctypes.c_int,
                                   ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint)
        if not print_window(hwnd, memory.GetSafeHdc(), 2):
            raise ctypes.WinError(ctypes.get_last_error())
        bgra = bitmap.GetBitmapBits(True)
        raw = bytearray()
        for y in range(height):
            row = bgra[y*width*4:(y+1)*width*4]
            rgb = bytearray(width*3)
            rgb[0::3], rgb[1::3], rgb[2::3] = row[2::4], row[1::4], row[0::4]
            raw.append(0)
            raw.extend(rgb)
        def chunk(kind, data):
            return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind+data) & 0xffffffff)
        data = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', width, height, 8, 2, 0, 0, 0))
        data += chunk(b'IDAT', zlib.compress(bytes(raw))) + chunk(b'IEND', b'')
        Path(path).write_bytes(data)
    finally:
        memory.SelectObject(old)
        wg.DeleteObject(bitmap.GetHandle())
        memory.DeleteDC()
        wg.ReleaseDC(hwnd, source.GetSafeHdc())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path('artifacts/ui'))
    parser.add_argument('--scale', type=float, default=1)
    parser.add_argument('--count', type=int)
    args = parser.parse_args()
    native.enable_dpi_awareness()
    from borderless.ui import Application
    from borderless.editor import PresetEditor
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        app = Application(PresetStore(Path(directory)/'presets.json'), Metrics(args.scale))
        initial = app.presets[0]
        if args.count == 1:
            app.presets = [initial]
        elif args.count is not None:
            app.presets = [Preset(f'Пресет {i+1}', initial.geometry, clear_bits=initial.clear_bits) for i in range(args.count)]
        target = None
        editor = None
        try:
            app.build_window(hidden=True)
            app.window.read(timeout=50)
            screenshot(app.window, args.output/'before-selection.png')
            print('Main:', app.window.size)
            if app.presets:
                target = wg.CreateWindowEx(wc.WS_EX_TOOLWINDOW | wc.WS_EX_LAYERED, 'Static', 'Окно проверки Borderless',
                                          wc.WS_OVERLAPPEDWINDOW, 100, 100, 640, 480, 0, 0, 0, None)
                wg.SetLayeredWindowAttributes(target, 0, 0, wc.LWA_ALPHA)
                wg.ShowWindow(target, wc.SW_SHOWNOACTIVATE)
                with patch('borderless.windows.os.getpid', return_value=-1):
                    app.selected = reference(target)
                    app.refresh()
                    app.apply(app.presets[0])
                    app.window.read(timeout=50)
                    screenshot(app.window, args.output/'after-apply.png')
                    app.controller.restore(app.selected)
            editor = PresetEditor(initial, lambda preset: None, metrics=Metrics(args.scale))
            editor.build(hidden=True)
            editor.draft.mode = MANUAL
            editor.refresh_mode()
            editor.resize()
            editor.window.read(timeout=50)
            screenshot(editor.window, args.output/'editor-manual.png')
            print('Editor:', editor.window.size)
        finally:
            if editor and editor.window:
                editor.window.close()
            app.controller.close()
            if target and wg.IsWindow(target):
                wg.DestroyWindow(target)
            if app.window:
                app.window.close()


if __name__ == '__main__':
    main()
