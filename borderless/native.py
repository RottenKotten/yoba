"""Typed Win32 entry points that are not supplied by pywin32."""

import ctypes as ct
from ctypes import wintypes as wt

user32 = ct.WinDLL('user32', use_last_error=True)
kernel32 = ct.WinDLL('kernel32', use_last_error=True)
HOOKPROC = ct.WINFUNCTYPE(ct.c_ssize_t, ct.c_int, wt.WPARAM, wt.LPARAM)


def bind(library, name, result, *args):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = args
    return function


set_hook = bind(user32, 'SetWindowsHookExW', wt.HANDLE, ct.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD)
unhook = bind(user32, 'UnhookWindowsHookEx', wt.BOOL, wt.HANDLE)
next_hook = bind(user32, 'CallNextHookEx', ct.c_ssize_t, wt.HANDLE, ct.c_int, wt.WPARAM, wt.LPARAM)
get_module = bind(kernel32, 'GetModuleHandleW', wt.HMODULE, wt.LPCWSTR)
get_system_dpi = bind(user32, 'GetDpiForSystem', wt.UINT)
get_window_dpi = bind(user32, 'GetDpiForWindow', wt.UINT, wt.HWND)
open_process = bind(kernel32, 'OpenProcess', wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
query_process_name = bind(kernel32, 'QueryFullProcessImageNameW', wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD))
close_handle = bind(kernel32, 'CloseHandle', wt.BOOL, wt.HANDLE)
get_ancestor = bind(user32, 'GetAncestor', wt.HWND, wt.HWND, wt.UINT)
get_shell_window = bind(user32, 'GetShellWindow', wt.HWND)
set_property = bind(user32, 'SetPropW', wt.BOOL, wt.HWND, wt.LPCWSTR, wt.HANDLE)
get_property = bind(user32, 'GetPropW', wt.HANDLE, wt.HWND, wt.LPCWSTR)
remove_property = bind(user32, 'RemovePropW', wt.HANDLE, wt.HWND, wt.LPCWSTR)


class MouseInfo(ct.Structure):
    _fields_ = [('pt', wt.POINT), ('mouseData', wt.DWORD), ('flags', wt.DWORD),
                ('time', wt.DWORD), ('extra', ct.c_size_t)]


class KeyboardInfo(ct.Structure):
    _fields_ = [('vkCode', wt.DWORD), ('scanCode', wt.DWORD), ('flags', wt.DWORD),
                ('time', wt.DWORD), ('extra', ct.c_size_t)]


def enable_dpi_awareness():
    function = bind(user32, 'SetProcessDpiAwarenessContext', wt.BOOL, wt.HANDLE)
    if not function(ct.c_void_p(-4)):
        error = ct.get_last_error()
        if error != 5:  # Awareness may already have been chosen by a manifest/host.
            raise ct.WinError(error)
