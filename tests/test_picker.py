import ctypes as ct
import unittest
from unittest.mock import patch

import win32con as wc

from borderless import native
from borderless.picker import WindowPicker, cancels_selection, target_at


class PickerTests(unittest.TestCase):
    def test_cancellation_keys(self):
        for key, flags in ((wc.VK_ESCAPE, 0), (wc.VK_LWIN, 0), (wc.VK_RWIN, 0), (wc.VK_TAB, 0x20)):
            self.assertTrue(cancels_selection(key, flags))
        self.assertFalse(cancels_selection(wc.VK_TAB, 0))
        self.assertFalse(cancels_selection(ord('A'), 0x20))

    def test_second_click_is_consumed_and_selected_on_release(self):
        picker = WindowPicker()
        picker.active = True
        info = native.MouseInfo()
        info.pt.x, info.pt.y = 123, 456
        with patch('borderless.picker.target_at', return_value=100) as target:
            self.assertEqual(picker._mouse(0, wc.WM_LBUTTONDOWN, ct.addressof(info)), 1)
            target.assert_called_once_with((123, 456))
            self.assertFalse(picker.done)
            self.assertEqual(picker._mouse(0, wc.WM_LBUTTONUP, ct.addressof(info)), 1)
        self.assertEqual(picker.poll(), ('selected', 100))
        self.assertFalse(picker.active)

    def test_alt_tab_passes_through_and_cancels(self):
        picker = WindowPicker()
        picker.active = True
        info = native.KeyboardInfo()
        info.vkCode, info.flags = wc.VK_TAB, 0x20
        with patch('borderless.picker.native.next_hook', return_value=7):
            self.assertEqual(picker._keyboard(0, wc.WM_SYSKEYDOWN, ct.addressof(info)), 7)
        self.assertEqual(picker.poll(), ('cancelled', None))

    def test_partial_hook_failure_releases_first_hook(self):
        picker = WindowPicker()
        with patch('borderless.picker.native.set_hook', side_effect=[123, None]), \
                patch('borderless.picker.native.unhook', return_value=True) as unhook:
            with self.assertRaises(OSError):
                picker.start()
            unhook.assert_called_once_with(123)
        self.assertFalse(picker.active)

    def test_real_hooks_install_and_release_without_processing_input(self):
        picker = WindowPicker()
        try:
            picker.start()
            self.assertIsNotNone(picker.mouse_hook)
            self.assertIsNotNone(picker.keyboard_hook)
        finally:
            picker.stop()
        self.assertIsNone(picker.mouse_hook)
        self.assertIsNone(picker.keyboard_hook)

    def test_child_hit_selects_root_window(self):
        with patch('borderless.picker.wg.WindowFromPoint', return_value=100), \
                patch('borderless.picker.native.get_ancestor', return_value=200) as ancestor, \
                patch('borderless.picker.win32process.GetWindowThreadProcessId', return_value=(1, -1)), \
                patch('borderless.picker.wg.GetClassName', return_value='Game'):
            self.assertEqual(target_at((10, 20)), 200)
            ancestor.assert_called_once_with(100, 2)

    def test_cancellation_prevents_pending_selection(self):
        picker = WindowPicker()
        picker.active = True
        picker.done = True
        picker.selected = 100
        picker.cancelled = True
        self.assertEqual(picker.poll(), ('cancelled', None))


if __name__ == '__main__':
    unittest.main()
