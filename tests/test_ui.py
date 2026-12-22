import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from types import SimpleNamespace

import PySimpleGUI as sg
import win32con as wc
import win32gui as wg

from borderless.presets import Geometry, Preset, PresetStore, BORDERLESS_BITS, NORMAL_BORDERLESS_BITS
from borderless.presentation import KEEP, SET, CLEAR, BARE, UNCHANGED, MANUAL
from borderless.editor import PresetEditor, edit_preset
from borderless.ui import Application, describe_error, PLACEHOLDER
from borderless.widgets import Metrics, DpiWatcher, DPI_CHANGED
from borderless.windows import reference, geometry


class EditorTests(unittest.TestCase):
    def build(self, preset=None, temporary=False):
        editor = PresetEditor(preset or Preset('Test', Geometry(0, 0, 640, 480)), lambda p: None,
                              temporary=temporary, metrics=Metrics(1))
        editor.build(hidden=True)
        self.addCleanup(editor.window.close)
        return editor

    def test_manual_ok_and_cancel(self):
        p = Preset('Ручной ввод', Geometry(0, 0, 640, 480))
        original_build = PresetEditor.build
        for action, expected in (('ok', [p]), ('cancel', [])):
            committed = []
            def build(editor, hidden=False):
                window = original_build(editor, hidden=True)
                window.write_event_value(action, None)
                return window
            with patch.object(PresetEditor, 'build', build):
                edit_preset(p, committed.append, temporary=True)
            self.assertEqual(committed, expected)

    def test_radios_search_keyboard_and_preserved_manual_draft(self):
        editor = self.build(Preset('Old', Geometry(0, 0, 640, 480), clear_bits=NORMAL_BORDERLESS_BITS))
        window = editor.window
        self.assertEqual(editor.draft.mode, MANUAL)
        # Native button invocation is the same command as a mouse click.
        window[('flag', 0x00800000, SET)].Widget.invoke()
        event, values = window.read(timeout=10)
        editor.handle(event, values)
        self.assertEqual(editor.draft.operations[0x00800000], SET)
        editor.radio_arrow(0x00800000, SET, 1)
        event, values = window.read(timeout=10)
        editor.handle(event, values)
        self.assertEqual(editor.draft.operations[0x00800000], CLEAR)
        editor.handle(('mode', BARE), {})
        editor.handle(('mode', UNCHANGED), {})
        self.assertEqual(editor.draft.masks(), (0, 0))
        editor.handle(('mode', MANUAL), {})
        self.assertEqual(editor.draft.masks(), (0, NORMAL_BORDERLESS_BITS))
        editor.handle('search', {'search': 'sizebox'})
        self.assertEqual(len(editor.visible_flags), 1)
        editor.handle('search', {'search': ''})
        editor.handle('changed', {})
        editor.handle(('flag', 0x00040000, KEEP), {})
        self.assertNotIn(0x00040000, [f.bit for f in editor.visible_flags])
        self.assertEqual(editor.draft.count, 4)
        editor.handle('changed', {})
        self.assertEqual(len(editor.visible_flags), 16)

    def test_monitor_selection_only_changes_quick_action_target(self):
        editor = self.build()
        old = editor.geometry()
        editor.monitors = [Geometry(0, 0, 3440, 1440), Geometry(-3440, 0, 3440, 1440)]
        editor.cycle_monitor(1)
        self.assertEqual(editor.geometry(), old)
        editor.window['width'].update('2560')
        editor.window['height'].update('1440')
        editor.handle('center', {})
        self.assertEqual(editor.geometry(), Geometry(-3000, 0, 2560, 1440))

    def test_partial_input_preview_does_not_mutate_or_correct(self):
        editor = self.build()
        for value in ('', '-'):
            editor.window['x'].update(value)
            with patch('borderless.windows.WindowController.apply') as apply:
                editor.preview()
                apply.assert_not_called()
            self.assertEqual(editor.window['x'].get(), value)
            self.assertTrue(editor.window['warning'].visible)

    def test_dpi_change_preserves_unfinished_input_and_style_draft(self):
        editor = self.build()
        editor.window['name'].update('Unsaved name')
        editor.window['x'].update('-')
        editor.window['width'].update('00640')
        editor.handle(('mode', MANUAL), {})
        editor.handle(('flag', 0x00800000, CLEAR), {})
        editor.window['search'].update('border')
        editor.handle('search', {'search': 'border'})
        editor.handle('changed', {})
        with patch('borderless.widgets.native.get_window_dpi', return_value=144):
            editor.handle(DPI_CHANGED, {DPI_CHANGED: 144})
        self.addCleanup(editor.window.close)
        self.assertEqual(editor.metrics, Metrics(1.5))
        self.assertEqual(editor.window['name'].get(), 'Unsaved name')
        self.assertEqual(editor.window['x'].get(), '-')
        self.assertEqual(editor.window['width'].get(), '00640')
        self.assertEqual(editor.window['search'].get(), 'border')
        self.assertEqual(editor.draft.operations[0x00800000], CLEAR)
        self.assertTrue(editor.changed_only)
        self.assertTrue(editor.window['warning'].visible)

    def test_center_replaces_only_coordinates_even_while_typing_minus(self):
        editor = self.build()
        editor.window['x'].update('-')
        editor.window['width'].update('00640')
        editor.preview()
        self.assertEqual(str(editor.window['center'].Widget.cget('state')), 'normal')
        editor.handle('center', {})
        self.assertEqual(editor.window['width'].get(), '00640')
        self.assertEqual(editor.geometry().width, 640)

    def test_metrics_keep_buttons_accessible(self):
        for scale in (1, 1.5, 2):
            editor = PresetEditor(Preset('Test', Geometry(0, 0, 640, 480), clear_bits=NORMAL_BORDERLESS_BITS),
                                  lambda p: None, metrics=Metrics(scale))
            try:
                editor.build(hidden=True)
                root = editor.window.TKroot
                ok = editor.window['ok'].Widget
                self.assertLessEqual(ok.winfo_rooty()-root.winfo_rooty()+ok.winfo_height(), root.winfo_height())
                self.assertLessEqual(root.winfo_height(), root.winfo_screenheight()-50)
            finally:
                editor.window.close()


class MainWindowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = PresetStore(Path(self.temp.name)/'presets.json')
        self.app = Application(self.store, Metrics(1))
        self.app.build_window(hidden=True)
        self.addCleanup(self.app.window.close)
        self.addCleanup(self.app.controller.close)

    def target(self, title='BWU test'):
        hwnd = wg.CreateWindowEx(wc.WS_EX_TOOLWINDOW | wc.WS_EX_LAYERED, 'Static', title,
                                wc.WS_OVERLAPPEDWINDOW, 100, 100, 640, 480, 0, 0, 0, None)
        wg.SetLayeredWindowAttributes(hwnd, 0, 0, wc.LWA_ALPHA)
        wg.ShowWindow(hwnd, wc.SW_SHOWNOACTIVATE)
        self.addCleanup(lambda: wg.DestroyWindow(hwnd) if wg.IsWindow(hwnd) else None)
        guard = patch('borderless.windows.os.getpid', return_value=-1)
        guard.start()
        self.addCleanup(guard.stop)
        return reference(hwnd)

    def test_no_target_and_menu_never_applies(self):
        app = self.app
        self.assertEqual(app.window['windows'].get(), PLACEHOLDER)
        for key in ('manual', 'restore', ('apply', app.presets[0].id)):
            self.assertEqual(str(app.window[key].Widget.cget('state')), 'disabled')
        with patch('borderless.ui.popup_menu') as menu, patch.object(app.controller, 'apply') as apply:
            app.handle(('menu', app.presets[0].id), {})
            menu.assert_called_once()
            apply.assert_not_called()

    def test_unchanged_poll_does_not_repaint_and_target_changes_still_update(self):
        app = self.app
        key = ('mark', app.presets[0].id)
        with patch.object(app.window['geometry'], 'update') as label, \
                patch.object(app.window[key], 'erase') as erase:
            app.show_geometry()
            app.show_geometry()
            label.assert_not_called()
            erase.assert_not_called()
            app.selected = self.target()
            app.show_geometry()
            label.assert_called_once()
            self.assertEqual(str(app.window['manual'].Widget.cget('state')), 'normal')

    def test_dpi_rebuild_keeps_target_snapshot_and_status(self):
        app = self.app
        app.selected = self.target()
        app.refresh()
        snapshot = app.controller.capture(app.selected)
        selected = app.selected
        app.status('Test message', error=True)
        with patch('borderless.widgets.native.get_window_dpi', return_value=144):
            app.handle(DPI_CHANGED, {DPI_CHANGED: 144})
        self.addCleanup(app.window.close)
        self.assertEqual(app.metrics, Metrics(1.5))
        self.assertEqual(app.selected.identity, selected.identity)
        self.assertIs(app.controller.snapshots[selected.hwnd], snapshot)
        self.assertEqual(app.window['status'].get(), 'Test message')
        self.assertEqual(str(app.window['restore'].Widget.cget('state')), 'normal')

    def test_move_without_resize_does_not_schedule_label_layout(self):
        app = self.app
        app._layout_size = (526, 400)
        with patch.object(app.window.TKroot, 'after') as schedule:
            app.on_configure(SimpleNamespace(widget=app.window.TKroot, width=526, height=400, x=800, y=100))
            schedule.assert_not_called()

    def test_live_highlight_and_last_applied_duplicate(self):
        app = self.app
        app.selected = self.target()
        app.refresh()
        a = Preset('A', Geometry(100, 100, 640, 480), clear_bits=NORMAL_BORDERLESS_BITS)
        b = Preset('B', a.geometry, clear_bits=a.clear_bits)
        app.save([a, b])
        app.rebuild()
        self.addCleanup(app.window.close)
        app.apply(b)
        self.assertEqual(app.active_preset, b.id)
        wg.SetWindowPos(app.selected.hwnd, 0, 200, 100, 650, 480, wc.SWP_NOZORDER | wc.SWP_NOACTIVATE)
        app.show_geometry()
        self.assertIsNone(app.active_preset)

    def test_cancel_capture_and_closed_target_do_not_select_another(self):
        app = self.app
        app.selected = self.target()
        original = app.selected
        app.refresh()
        with patch.object(app.picker, 'poll', return_value=('cancelled', None)):
            app.poll_picker()
        self.assertEqual(app.selected.identity, original.identity)
        self.target('Other')
        wg.DestroyWindow(original.hwnd)
        app.show_geometry()
        self.assertIsNone(app.selected)
        self.assertEqual(app.window['windows'].get(), PLACEHOLDER)

    def test_open_list_refreshes_and_long_duplicate_titles_remain_distinct(self):
        app = self.app
        title = 'Очень длинное название окна ' * 10
        first, second = self.target(title), self.target(title)
        app.selected = first
        app.open_list()
        self.assertEqual(app.selected.identity, first.identity)
        labels = [label for label, ref in app.choices.items() if ref.hwnd in (first.hwnd, second.hwnd)]
        self.assertEqual(len(set(labels)), 2)
        self.assertTrue(all('…' in label and 'PID' in label for label in labels))
        self.assertEqual(app.window['windows'].TooltipObject.text, first.label)

    def test_denied_operation_and_failed_restore_keep_snapshot(self):
        app = self.app
        app.selected = self.target()
        app.refresh()
        app.apply(app.presets[0])
        original = app.controller.snapshots[app.selected.hwnd]
        error = OSError(5, 'Access denied')
        error.winerror = 5
        with patch.object(app.controller, 'restore', side_effect=error):
            with self.assertRaises(OSError):
                app.handle('restore', {})
        self.assertIs(app.controller.snapshots[app.selected.hwnd], original)
        app.show_geometry()
        self.assertEqual(str(app.window['restore'].Widget.cget('state')), 'normal')
        self.assertIn('Отказано', describe_error(error))

    def test_mismatched_result_is_not_marked_successful(self):
        app = self.app
        app.selected = self.target()
        app.refresh()
        with patch.object(app.controller, 'apply', side_effect=lambda ref, preset: app.controller.capture(ref)):
            app.apply(app.presets[0])
        self.assertIsNone(app.active_preset)
        self.assertTrue(app.window['status'].visible)

    def test_delete_does_not_change_target_or_lose_restore(self):
        app = self.app
        app.selected = self.target()
        app.refresh()
        preset = app.presets[0]
        app.apply(preset)
        snapshot = app.controller.snapshots[app.selected.hwnd]
        actual = geometry(app.selected.hwnd)
        with patch('borderless.ui.sg.popup_yes_no', return_value='Yes'):
            app.handle(('delete', preset.id), {})
        self.addCleanup(app.window.close)
        self.assertEqual(geometry(app.selected.hwnd), actual)
        self.assertIs(app.controller.snapshots[app.selected.hwnd], snapshot)
        self.assertEqual(str(app.window['restore'].Widget.cget('state')), 'normal')

    def test_zero_one_twenty_presets_at_three_scales(self):
        self.app.window.close()
        for scale in (1, 1.5, 2):
            for count in (0, 1, 20):
                app = Application(self.store, Metrics(scale))
                app.presets = [Preset(f'Preset {i}', Geometry(0, 0, 640, 480)) for i in range(count)]
                try:
                    app.build_window(hidden=True)
                    app.window.refresh()
                    scroll = app.window['presets-scroll']
                    if count <= 1:
                        self.assertFalse(scroll.vsb.winfo_manager(), (scale, count))
                    else:
                        self.assertTrue(scroll.vsb.winfo_manager(), (scale, count))
                    root = app.window.TKroot
                    restore = app.window['restore'].Widget
                    self.assertLessEqual(restore.winfo_rooty()-root.winfo_rooty()+restore.winfo_height(), root.winfo_height())
                    app.window.set_size((app.metrics.px(420), app.window.size[1]+app.metrics.px(100)))
                    app.window.refresh()
                    pick = app.window['pick'].Widget
                    self.assertGreaterEqual(pick.winfo_width(), app.metrics.px(40))
                finally:
                    app.controller.close()
                    app.window.close()


class DpiWatcherTests(unittest.TestCase):
    def test_only_changed_nonzero_dpi_posts_one_event(self):
        window = Mock()
        watcher = DpiWatcher(window, Metrics(1))
        with patch('borderless.widgets.native.get_ancestor', return_value=123), \
                patch('borderless.widgets.native.get_window_dpi', side_effect=[96, 0, 144, 144]):
            watcher.check()
            watcher.check()
            window.write_event_value.assert_not_called()
            watcher.check()
            watcher.check()
            window.write_event_value.assert_called_once_with(DPI_CHANGED, 144)
