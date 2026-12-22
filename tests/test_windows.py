"""Real Win32 integration using only invisible windows owned by the test process."""

import unittest
from unittest.mock import patch

import win32con as wc
import win32gui as wg

from borderless import native
from borderless.presets import Geometry, Preset, NORMAL_BORDERLESS_BITS
from borderless.windows import WindowController, geometry, reference, list_windows


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.hwnd = wg.CreateWindowEx(wc.WS_EX_TOOLWINDOW | wc.WS_EX_LAYERED, 'Static', 'BWU test',
                                     wc.WS_OVERLAPPEDWINDOW, 100, 100, 500, 400, 0, 0, 0, None)
        wg.SetLayeredWindowAttributes(self.hwnd, 0, 0, wc.LWA_ALPHA)
        wg.ShowWindow(self.hwnd, wc.SW_SHOWNOACTIVATE)
        self.controller = WindowController()
        self.ref = reference(self.hwnd)
        # Only the self-target guard is bypassed; the real APIs remain in use.
        self.own_process = patch('borderless.windows.os.getpid', return_value=-1)
        self.own_process.start()

    def tearDown(self):
        self.controller.close()
        self.own_process.stop()
        if wg.IsWindow(self.hwnd):
            wg.DestroyWindow(self.hwnd)

    def test_apply_twice_refresh_restore_original(self):
        before = geometry(self.hwnd)
        style = wg.GetWindowLong(self.hwnd, wc.GWL_STYLE)
        exstyle = wg.GetWindowLong(self.hwnd, wc.GWL_EXSTYLE)
        requested = Geometry(200, 150, 640, 480)
        self.controller.apply(self.ref, Preset('Без рамки', requested, clear_bits=NORMAL_BORDERLESS_BITS))
        self.assertEqual(geometry(self.hwnd), requested)
        snapshot = self.controller.snapshots[self.hwnd]
        list_windows()
        self.controller.prune()
        self.controller.apply(self.ref, Preset('Другой', Geometry(0, 0, 800, 600)))
        self.assertIs(self.controller.snapshots[self.hwnd], snapshot)
        self.controller.restore(self.ref)
        self.assertEqual(geometry(self.hwnd), before)
        self.assertEqual(wg.GetWindowLong(self.hwnd, wc.GWL_STYLE), style)
        self.assertEqual(wg.GetWindowLong(self.hwnd, wc.GWL_EXSTYLE), exstyle)

    def test_invalid_input_does_not_capture_or_modify(self):
        before = geometry(self.hwnd)
        with self.assertRaises(ValueError):
            self.controller.apply(self.ref, Preset('Ошибка', Geometry(0, 0, 0, 100)))
        self.assertEqual(geometry(self.hwnd), before)
        self.assertFalse(self.controller.snapshots)

    def test_closed_window_snapshot_removed(self):
        self.controller.capture(self.ref)
        wg.DestroyWindow(self.hwnd)
        self.controller.prune()
        self.assertFalse(self.controller.snapshots)
        with self.assertRaises(ValueError):
            self.controller.restore(self.ref)

    def test_marker_loss_prevents_restoring_reused_handle(self):
        self.controller.capture(self.ref)
        native.remove_property(self.hwnd, self.controller.property_name)
        with self.assertRaises(ValueError):
            self.controller.restore(self.ref)

    def test_hidden_disabled_window_can_be_restored(self):
        self.controller.apply(self.ref, Preset('Скрыть', Geometry(100, 100, 500, 400),
                                               set_bits=wc.WS_DISABLED, clear_bits=wc.WS_VISIBLE))
        self.assertFalse(wg.IsWindowVisible(self.hwnd))
        self.assertFalse(wg.IsWindowEnabled(self.hwnd))
        self.controller.restore(self.ref)
        self.assertTrue(wg.IsWindowVisible(self.hwnd))
        self.assertTrue(wg.IsWindowEnabled(self.hwnd))

    def test_original_maximized_state_restored(self):
        wg.ShowWindow(self.hwnd, wc.SW_SHOWMAXIMIZED)
        self.controller.apply(self.ref, Preset('Обычное', Geometry(100, 100, 600, 400),
                                               clear_bits=NORMAL_BORDERLESS_BITS))
        self.assertFalse(wg.GetWindowLong(self.hwnd, wc.GWL_STYLE) & wc.WS_MAXIMIZE)
        self.controller.restore(self.ref)
        self.assertTrue(wg.GetWindowLong(self.hwnd, wc.GWL_STYLE) & wc.WS_MAXIMIZE)

    def test_duplicate_titles_are_distinct(self):
        other = wg.CreateWindowEx(wc.WS_EX_TOOLWINDOW | wc.WS_EX_LAYERED, 'Static', 'BWU test',
                                 wc.WS_OVERLAPPEDWINDOW, 0, 0, 100, 100, 0, 0, 0, None)
        try:
            wg.SetLayeredWindowAttributes(other, 0, 0, wc.LWA_ALPHA)
            wg.ShowWindow(other, wc.SW_SHOWNOACTIVATE)
            matches = [ref for ref in list_windows() if ref.title == 'BWU test']
            self.assertEqual(len(matches), 2)
            self.assertEqual(len({ref.label for ref in matches}), 2)
        finally:
            wg.DestroyWindow(other)

    def test_popup_high_bit_and_unmodified_extended_style(self):
        exstyle = wg.GetWindowLong(self.hwnd, wc.GWL_EXSTYLE)
        self.controller.apply(self.ref, Preset('Popup', Geometry(100, 100, 500, 400),
                                               set_bits=wc.WS_POPUP & 0xFFFFFFFF, clear_bits=wc.WS_CHILD))
        self.assertTrue(wg.GetWindowLong(self.hwnd, wc.GWL_STYLE) & wc.WS_POPUP)
        self.assertEqual(wg.GetWindowLong(self.hwnd, wc.GWL_EXSTYLE), exstyle)
        self.controller.restore(self.ref)

    def test_snapshot_marker_removed_on_close(self):
        snapshot = self.controller.capture(self.ref)
        self.assertEqual(native.get_property(self.hwnd, self.controller.property_name), snapshot.marker)
        self.controller.close()
        self.assertIsNone(native.get_property(self.hwnd, self.controller.property_name))

    def test_three_applications_restore_the_first_state(self):
        before = geometry(self.hwnd)
        style = wg.GetWindowLong(self.hwnd, wc.GWL_STYLE)
        for i in range(3):
            self.controller.apply(self.ref, Preset(str(i), Geometry(200+i*10, 150, 640+i*10, 480),
                                                   clear_bits=NORMAL_BORDERLESS_BITS))
        self.controller.restore(self.ref)
        self.assertEqual(geometry(self.hwnd), before)
        self.assertEqual(wg.GetWindowLong(self.hwnd, wc.GWL_STYLE), style)

    def test_a_b_a_have_independent_original_states(self):
        other = wg.CreateWindowEx(wc.WS_EX_TOOLWINDOW | wc.WS_EX_LAYERED, 'Static', 'Second target',
                                 wc.WS_OVERLAPPEDWINDOW, 50, 50, 400, 300, 0, 0, 0, None)
        wg.SetLayeredWindowAttributes(other, 0, 0, wc.LWA_ALPHA)
        wg.ShowWindow(other, wc.SW_SHOWNOACTIVATE)
        try:
            before_a, before_b = geometry(self.hwnd), geometry(other)
            ref_b = reference(other)
            self.controller.apply(self.ref, Preset('A1', Geometry(0, 0, 800, 600)))
            self.controller.apply(ref_b, Preset('B', Geometry(20, 0, 900, 600)))
            self.controller.apply(self.ref, Preset('A2', Geometry(40, 0, 1000, 600)))
            self.controller.restore(self.ref)
            self.assertEqual(geometry(self.hwnd), before_a)
            self.assertNotEqual(geometry(other), before_b)
            self.controller.restore(ref_b)
            self.assertEqual(geometry(other), before_b)
        finally:
            wg.DestroyWindow(other)


if __name__ == '__main__':
    unittest.main()
