"""Launch the frozen app twice and verify persistent presets beside its EXE.

Only a copy under the repository's build directory is run. No target windows
are selected or modified. Test-owned application windows are closed normally.
"""

import argparse
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import win32con as wc
import win32gui as wg
import win32process

from borderless import native


class ProcessEntry(ct.Structure):
    _fields_ = [('size', wt.DWORD), ('usage', wt.DWORD), ('pid', wt.DWORD),
                ('heap', ct.c_size_t), ('module', wt.DWORD), ('threads', wt.DWORD),
                ('parent', wt.DWORD), ('priority', wt.LONG), ('flags', wt.DWORD),
                ('executable', wt.WCHAR * 260)]


snapshot = native.bind(native.kernel32, 'CreateToolhelp32Snapshot', wt.HANDLE, wt.DWORD, wt.DWORD)
first = native.bind(native.kernel32, 'Process32FirstW', wt.BOOL, wt.HANDLE, ct.POINTER(ProcessEntry))
next_process = native.bind(native.kernel32, 'Process32NextW', wt.BOOL, wt.HANDLE, ct.POINTER(ProcessEntry))
terminate = native.bind(native.kernel32, 'TerminateProcess', wt.BOOL, wt.HANDLE, wt.UINT)
wait_process = native.bind(native.kernel32, 'WaitForSingleObject', wt.DWORD, wt.HANDLE, wt.DWORD)


def descendants(pid):
    handle = snapshot(2, 0)
    if handle == ct.c_void_p(-1).value:
        raise ct.WinError(ct.get_last_error())
    parents = {}
    try:
        entry = ProcessEntry()
        entry.size = ct.sizeof(entry)
        success = first(handle, ct.byref(entry))
        while success:
            parents[entry.pid] = entry.parent
            success = next_process(handle, ct.byref(entry))
    finally:
        native.close_handle(handle)
    owned = {pid}
    while True:
        children = {child for child, parent in parents.items() if parent in owned}
        if children <= owned:
            return owned
        owned |= children


def launch_and_close(executable):
    startup = subprocess.STARTUPINFO()
    startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = wc.SW_HIDE
    process = subprocess.Popen([str(executable)], cwd=executable.parent, startupinfo=startup)
    owned = {process.pid}
    try:
        deadline = time.monotonic() + 30
        main_window = None
        while time.monotonic() < deadline and process.poll() is None:
            owned = descendants(process.pid)
            windows = []
            def visit(hwnd, _):
                if win32process.GetWindowThreadProcessId(hwnd)[1] in owned:
                    windows.append((hwnd, wg.GetWindowText(hwnd)))
            wg.EnumWindows(visit, None)
            fatal = next((hwnd for hwnd, title in windows if title == 'Unhandled exception in script'), None)
            if fatal:
                details = []
                wg.EnumChildWindows(fatal, lambda hwnd, _: details.append(wg.GetWindowText(hwnd)), None)
                wg.PostMessage(fatal, wc.WM_CLOSE, 0, 0)
                process.wait(timeout=15)
                log = executable.with_suffix('.log')
                if log.exists():
                    details.append(log.read_text(encoding='utf-8'))
                raise RuntimeError('Frozen application startup failed: ' + '\n'.join(details))
            main_window = next((hwnd for hwnd, title in windows if title == 'YOBA' and wg.IsWindowVisible(hwnd)), None)
            if main_window:
                break
            time.sleep(.1)
        if main_window is None:
            raise RuntimeError(f'Frozen application did not open its main window (exit={process.poll()}).')
        path = executable.with_name('presets.json')
        presets = json.loads(path.read_text(encoding='utf-8'))
        if presets.get('version') != 1:
            raise RuntimeError('Unexpected preset file format.')
        wg.PostMessage(main_window, wc.WM_CLOSE, 0, 0)
        if process.wait(timeout=15) != 0:
            raise RuntimeError('Frozen application exited with an error.')
        return path.read_bytes()
    finally:
        if process.poll() is None:
            for pid in owned - {process.pid}:
                handle = native.open_process(0x100001, False, pid)
                if handle:
                    terminate(handle, 1)
                    wait_process(handle, 10000)
                    native.close_handle(handle)
            process.kill()
            process.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('executable', type=Path)
    args = parser.parse_args()
    build_root = Path(__file__).resolve().parent.parent / 'build'
    build_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='exe-smoke-', dir=build_root) as directory:
        folder = Path(directory).resolve()
        if not folder.is_relative_to(build_root.resolve()):
            raise RuntimeError('Test directory must remain within the build directory.')
        executable = folder / args.executable.name
        shutil.copy2(args.executable.resolve(), executable)
        saved = launch_and_close(executable)
        if launch_and_close(executable) != saved:
            raise RuntimeError('The second launch changed the saved presets.')
    print('EXE smoke check: two successful launches, normal exit, persistent presets preserved.')


if __name__ == '__main__':
    main()
