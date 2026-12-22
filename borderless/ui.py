"""Compact native main window. Preset selection always reflects the live target."""

import configparser
import os
from tkinter import ttk

import PySimpleGUI as sg
import win32con as wc
import win32gui as wg

from .editor import edit_preset
from .paths import application_directory
from .picker import WindowPicker
from .presets import BORDERLESS_BITS, Preset, PresetStore, default_presets, import_profiles
from .presentation import matching_preset, monitor_indices
from .windows import WindowController, desktop_geometry, geometry, list_windows, monitors, reference
from .widgets import (BG, FIELD, BORDER, TEXT, MUTED, ACCENT, ACTIVE, ERROR, Metrics,
                      theme, button, box, finish_controls, configure_scroll, vector_button,
                      graph_scene, ellipsis, popup_menu, DpiWatcher, DPI_CHANGED)
from .strings import text

ROOT = application_directory()
ERRORS = (OSError, ValueError, wg.error, configparser.Error)
REFRESH_ITEM = text('ui.refresh')
PLACEHOLDER = text('ui.choose_placeholder')


def describe_error(error):
    if getattr(error, 'winerror', None) == 5:
        return text('ui.access_denied')
    return str(error)


def error_message(error):
    sg.popup_error(describe_error(error), title=text('ui.action_failed'), keep_on_top=True)


class Application:
    def __init__(self, store, metrics=None):
        self.store = store
        self.metrics = metrics or Metrics.system()
        self.controller, self.picker = WindowController(), WindowPicker()
        self.selected = None
        self.choices = {}
        self.last_applied = {}
        self.active_preset = None
        self.hovered = None
        self.window = None
        self.hidden = False
        self._resize_job = None
        self._status = ('', False)
        self.screens = monitors()
        if store.path.exists():
            self.presets = store.load()
        else:
            self.presets = default_presets(self.screens, desktop_geometry(), os.getenv('YOBA_TEST_PRESETS') == '1')
            self.store.save(self.presets)

    def build_window(self, location=None, hidden=False, size=None):
        theme()
        self._painted = {}
        self._layout_size = None
        self.hidden = hidden
        m = self.metrics
        rows = []
        for p in self.presets:
            mini = sg.Graph((m.px(60), m.px(34)), (0, m.px(34)), (m.px(60), 0),
                            key=('map', p.id), background_color=BG, enable_events=True, tooltip=text('ui.apply'), pad=(0, 0))
            preset_text = sg.Column([[button(p.name, ('apply', p.id), font=m.font(14, True), expand_x=True,
                                      tooltip=text('ui.apply'), disabled=True)],
                              [sg.Text('', key=('detail', p.id), font=m.font(12, mono=True), text_color=MUTED,
                                       pad=(m.px(7), 0), expand_x=True, enable_events=True, tooltip=text('ui.apply'))]],
                             key=('text', p.id), expand_x=True, pad=(0, 0))
            mark = sg.Graph((m.px(20), m.px(24)), (0, 24), (20, 0), key=('mark', p.id),
                            background_color=BG, enable_events=True, pad=(0, 0), tooltip=text('ui.apply'))
            row = sg.Column([[mini, preset_text, mark,
                              box(button(text('ui.preset_actions'), ('menu', p.id), tooltip=text('ui.preset_actions_named', name=p.name)), 32, 32, m)]],
                            size=(m.px(486), m.px(64)), key=('row', p.id), expand_x=True,
                            vertical_alignment='center', pad=(0, m.px(2)), metadata='fixed-box')
            rows.append([row])
        if not rows:
            rows = [[sg.Text(text('ui.no_presets'), text_color=MUTED, pad=(0, m.px(10)))],
                    [button(text('ui.add_monitors'), 'empty-monitors', button_color=(ACCENT, BG))]]
        list_height = min(5, len(self.presets)) * 68 if self.presets else 96
        layout = [
            [sg.Text(text('ui.application_window'), font=m.font(13), text_color=MUTED, pad=(0, m.px(5)))],
            [sg.Column([[sg.Combo([PLACEHOLDER, REFRESH_ITEM], default_value=PLACEHOLDER, readonly=True,
                                 enable_events=True, key='windows', size=(1, 1), expand_x=True, pad=(0, 0),
                                 tooltip=text('ui.choose_tooltip'))]], expand_x=True,
                       size=(m.px(424), m.px(44)), pad=((0, m.px(8)), 0), metadata='fixed-box'),
             box(button(text('ui.pick_window'), 'pick', tooltip=text('ui.pick_tooltip')),
                 44, 44, m)],
            [sg.Text(text('ui.choose_hint'), key='geometry', size=(1, 1),
                     expand_x=True, font=m.font(12), text_color=MUTED, pad=(0, m.px(7)))],
            [sg.pin(sg.Text('', key='status', text_color=ERROR, size=(1, 2), expand_x=True,
                           visible=False, font=m.font(12), pad=(0, 0)))],
            [sg.Text(text('ui.presets'), font=m.font(14, True), pad=(0, m.px(7))), sg.Push(),
             button(text('ui.new_preset'), 'new', font=m.font(13), button_color=(ACCENT, BG)),
             box(button(text('ui.preset_menu'), 'general-menu', tooltip=text('ui.preset_menu')), 32, 32, m)],
            [sg.Column(rows, key='presets-scroll', scrollable=True, vertical_scroll_only=True,
                       size=(m.px(486), m.px(list_height)), expand_x=True, expand_y=True,
                       pad=(0, 0), sbar_width=m.px(12))],
            [sg.HorizontalSeparator(color=BORDER, pad=(0, m.px(10)))],
            [button(text('ui.manual'), 'manual', font=m.font(13), disabled=True), sg.Push(),
             button(text('ui.restore'), 'restore', font=m.font(13), disabled=True)],
        ]
        self.window = sg.Window(text('ui.title'), layout, finalize=True, resizable=True, font=m.font(),
                                margins=(m.px(20), m.px(12)), element_padding=(m.px(3), 0),
                                location=location or (None, None), alpha_channel=0 if hidden else 1, ttk_theme='clam')
        finish_controls(self.window, m)
        self.window['status'].Widget.configure(wraplength=m.px(480))
        configure_scroll(self.window['presets-scroll'])
        vector_button(self.window['pick'], 'pick', m, text('ui.pick_window'))
        self.window.TKroot.iconphoto(True, self.window['pick'].Widget._borderless_icon)
        vector_button(self.window['general-menu'], 'more', m, text('ui.preset_menu'))
        combo = self.window['windows'].Widget
        style = ttk.Style(combo)
        style.configure('Borderless.TCombobox', fieldbackground=FIELD, background=FIELD, foreground=TEXT,
                        bordercolor=BORDER, arrowcolor=MUTED, padding=m.px(8))
        style.map('Borderless.TCombobox', fieldbackground=[('readonly', FIELD)],
                  foreground=[('readonly', TEXT)], selectbackground=[('readonly', FIELD)], selectforeground=[('readonly', TEXT)])
        combo.configure(style='Borderless.TCombobox', postcommand=self.open_list)
        combo_frame = combo.master.master.master.master
        picker_frame = self.window['pick'].Widget.master.master.master.master
        picker_frame.pack_configure(side='right', before=combo_frame)
        combo.bind('<<ComboboxSelected>>', lambda e: self.window.TKroot.after_idle(self.target_tooltip), add='+')
        self.window.bind('<F5>', 'refresh')
        for p in self.presets:
            vector_button(self.window[('menu', p.id)], 'more', m, text('ui.preset_actions_named', name=p.name))
            apply_widget = self.window[('apply', p.id)].Widget
            apply_widget.configure(anchor='w', width=1)
            tip = self.window[('apply', p.id)].TooltipObject
            apply_widget.bind('<FocusIn>', lambda e, identity=p.id, t=tip: (self.hover_row(identity, True), t.showtip()), add='+')
            apply_widget.bind('<FocusOut>', lambda e, identity=p.id, t=tip: (self.hover_row(identity, False), t.hidetip()), add='+')
            for key in (('row', p.id), ('map', p.id), ('detail', p.id), ('mark', p.id), ('apply', p.id)):
                widget = self.window[key].Widget
                widget.bind('<Enter>', lambda e, identity=p.id: self.hover_row(identity, True), add='+')
                widget.bind('<Leave>', lambda e, identity=p.id: self.hover_row(identity, False), add='+')
            # Bind the entire apply area, excluding the menu's container and
            # native buttons (their own commands run on button release).
            row_widget = self.window[('row', p.id)].Widget
            menu_box = self.window[('menu', p.id)].Widget.master.master.master.master
            def bind_area(widget, identity=p.id, excluded=menu_box):
                if widget == excluded or widget.winfo_class() == 'Button':
                    return
                widget.bind('<Button-1>', lambda e: self.window.write_event_value(('apply', identity), None))
                for child in widget.winfo_children():
                    bind_area(child, identity, excluded)
            bind_area(row_widget)
        self.window.refresh()
        height = self.window.TKroot.winfo_reqheight()
        self.window.set_size(size or (m.px(526), height))
        self.window.TKroot.minsize(m.px(420), m.px(250))
        self.window.TKroot.bind('<Configure>', self.on_configure, add='+')
        self.refresh()
        self.layout_labels()
        self.dpi_watcher = DpiWatcher(self.window, m)

    def on_configure(self, event):
        if event.widget != self.window.TKroot:
            return
        size = (event.width, event.height)
        if size == self._layout_size:
            return
        self._layout_size = size
        if self._resize_job:
            self.window.TKroot.after_cancel(self._resize_job)
        self._resize_job = self.window.TKroot.after(80, self.layout_labels)

    def layout_labels(self):
        self._resize_job = None
        if not self.window or self.window.was_closed():
            return
        self.window.refresh()
        for p in self.presets:
            widget = self.window[('apply', p.id)].Widget
            label = ellipsis(p.name, widget, max(self.metrics.px(80), widget.winfo_width()-self.metrics.px(18)))
            self.update_control(('apply', p.id), text=label)
            if self._painted.get(('tooltip', p.id)) != p.name:
                self.window[('apply', p.id)].set_tooltip(text('ui.apply_name', name=p.name))
                self._painted[('tooltip', p.id)] = p.name
            indices = monitor_indices(p.geometry, self.screens)
            detail = f'{p.geometry.width} × {p.geometry.height}'
            if len(self.screens) > 1:
                detail += ' · ' + self.monitor_caption(indices)
            self.update_control(('detail', p.id), text=detail)
            bounds = desktop_geometry() if len(indices) > 1 else self.screens[indices[0]]
            graph_scene(self.window[('map', p.id)], bounds, [self.screens[i] for i in indices], p.geometry, mini=True)
        self.update_choices()

    @staticmethod
    def monitor_caption(indices):
        return text('ui.monitor' if len(indices) == 1 else 'ui.monitors') + ', '.join(str(i+1) for i in indices)

    def hover_row(self, identity, hover=None):
        if hover is True:
            self.hovered = identity
        elif hover is False and self.hovered == identity:
            self.hovered = None
        color = ACTIVE if self.active_preset == identity else FIELD if self.hovered == identity and self.selected else BG
        if self._painted.get(('color', identity)) == color:
            return
        self._painted[('color', identity)] = color
        row = self.window[('row', identity)].Widget
        def paint(widget):
            if widget.winfo_class() in ('Frame', 'Label', 'Canvas', 'Button'):
                widget.configure(background=color)
            for child in widget.winfo_children():
                paint(child)
        paint(row)

    def update_choices(self):
        if not self.window:
            return
        refs = list(self.choices.values())
        combo = self.window['windows'].Widget
        width = max(self.metrics.px(250), combo.winfo_width()-self.metrics.px(30))
        self.choices = {}
        # Process and PID stay visible even when the title needs truncation.
        for ref in refs:
            suffix = f' · {ref.process or text("system.process")} · PID {ref.pid}'
            if sum(r.title == ref.title and r.pid == ref.pid for r in refs) > 1:
                suffix += f' · {ref.hwnd:#x}'
            title = ellipsis(ref.title or text('system.no_title'), combo, max(self.metrics.px(50), width-self.metrics.px(len(suffix)*6)))
            label = title + suffix
            if label in self.choices:
                label += f' · {ref.hwnd:#x}'
            self.choices[label] = ref
        chosen = next((name for name, ref in self.choices.items() if self.selected and ref.identity == self.selected.identity), PLACEHOLDER)
        self.window['windows'].update(values=[PLACEHOLDER, *self.choices, REFRESH_ITEM], value=chosen)
        self.target_tooltip()

    def target_tooltip(self):
        self.window['windows'].set_tooltip(self.selected.label if self.selected else text('ui.choose_tooltip'))

    def open_list(self):
        try:
            self.refresh()
        except ERRORS as exc:
            self.status(describe_error(exc), error=True)

    def refresh(self):
        self.controller.prune()
        self.screens = monitors()
        refs = list_windows()
        extra = [s.ref for s in self.controller.snapshots.values()]
        if self.selected:
            extra.append(self.selected)
        for ref in extra:
            try:
                self.controller.validate(ref)
                if not any(r.hwnd == ref.hwnd for r in refs):
                    refs.append(reference(ref.hwnd))
            except (ValueError, wg.error):
                pass
        old = self.selected
        self.selected = next((r for r in refs if old and r.identity == old.identity), None)
        self.choices = {ref.label: ref for ref in refs}
        self.update_choices()
        if old and self.selected is None:
            self.status(text('ui.closed'), error=True)
        self.show_geometry()

    def status(self, message='', error=False):
        self._status = (message, error)
        was_visible = self.window['status'].visible
        self.window['status'].update(message, visible=bool(message), text_color=ERROR if error else MUTED)
        if message:
            self.window['status'].set_tooltip(message)
        if was_visible != bool(message):
            width, height = self.window.size
            delta = self.window['status'].Widget.winfo_reqheight()
            maximum = self.window.TKroot.winfo_screenheight()-self.metrics.px(100)
            self.window.set_size((width, min(maximum, max(self.metrics.px(250), height+(delta if message else -delta)))))

    def update_control(self, key, **values):
        """Avoid Tcl calls when the displayed value/state has not changed."""
        changed = {name: value for name, value in values.items()
                   if self._painted.get((key, name), object()) != value}
        if changed:
            text = changed.pop('text', None)
            if text is None:
                self.window[key].update(**changed)
            else:
                self.window[key].update(text, **changed)
            for name, value in values.items():
                self._painted[(key, name)] = value

    def show_geometry(self):
        self.controller.prune()
        active = None
        geometry_text = text('ui.choose_hint')
        if self.selected:
            try:
                self.controller.validate(self.selected)
                g = geometry(self.selected.hwnd)
                style = wg.GetWindowLong(self.selected.hwnd, wc.GWL_STYLE) & 0xFFFFFFFF
                indices = monitor_indices(g, self.screens)
                frame = text('ui.borderless' if style & BORDERLESS_BITS == 0 else 'ui.framed')
                geometry_text = f'{self.monitor_caption(indices)} · {g.width} × {g.height} · {frame}'
                active = matching_preset(self.presets, g, style, self.last_applied.get(self.selected.identity))
            except (ValueError, wg.error) as exc:
                if isinstance(exc, ValueError) or getattr(exc, 'winerror', None) == 1400:
                    self.selected = None
                    self.update_choices()
                self.status(describe_error(exc), error=True)
        self.active_preset = active
        self.update_control('geometry', text=geometry_text)
        self.update_control('manual', disabled=self.selected is None)
        can_restore = self.selected is not None and self.selected.hwnd in self.controller.snapshots
        self.update_control('restore', disabled=not can_restore)
        for p in self.presets:
            self.update_control(('apply', p.id), disabled=self.selected is None)
            self.hover_row(p.id)
            marked = p.id == active
            if self._painted.get(('mark', p.id)) == marked:
                continue
            self._painted[('mark', p.id)] = marked
            graph = self.window[('mark', p.id)]
            graph.erase()
            color = ACCENT if p.id == active else MUTED
            if p.id == active:
                graph.draw_lines([(3, 12), (8, 17), (17, 7)], color=color, width=2)
            else:
                graph.draw_line((3, 12), (17, 12), color=color, width=1)
                graph.draw_lines([(12, 7), (17, 12), (12, 17)], color=color, width=1)

    def require_window(self):
        if self.selected is None:
            raise ValueError(text('ui.select_first'))
        self.controller.validate(self.selected)
        return self.selected

    def save(self, presets):
        self.store.save(presets)
        self.presets = presets

    def rebuild(self, metrics=None):
        location = self.window.current_location()
        size = self.window.size
        scroll = self.window['presets-scroll'].TKColFrame.canvas.yview()[0]
        message, error = self._status
        if metrics is not None:
            ratio = metrics.scale / self.metrics.scale
            size = tuple(round(value * ratio) for value in size)
            self.metrics = metrics
        if self._resize_job:
            self.window.TKroot.after_cancel(self._resize_job)
            self._resize_job = None
        self.dpi_watcher.close()
        self.window.close()
        self.build_window(location, hidden=self.hidden, size=size)
        # The saved size already includes the status row, if visible.
        self.window['status'].update(message, visible=bool(message), text_color=ERROR if error else MUTED)
        if message:
            self.window['status'].set_tooltip(message)
        self.window.refresh()
        self.window['presets-scroll'].TKColFrame.canvas.yview_moveto(scroll)

    def apply(self, preset, ref=None):
        ref = ref or self.require_window()
        self.controller.apply(ref, preset)
        self.controller.validate(ref)
        actual, style = geometry(ref.hwnd), wg.GetWindowLong(ref.hwnd, wc.GWL_STYLE) & 0xFFFFFFFF
        success = matching_preset([preset], actual, style) is not None
        if success:
            self.last_applied[ref.identity] = preset.id
        self.show_geometry()
        if success:
            self.status()
        else:
            self.status(text('ui.apply_failed', width=actual.width, height=actual.height, x=actual.x, y=actual.y), error=True)

    def handle(self, event, values):
        if event == DPI_CHANGED:
            self.rebuild(Metrics(values[event] / 96))
        elif event == 'refresh':
            self.refresh()
        elif event == 'windows':
            value = values['windows']
            if value == REFRESH_ITEM:
                self.refresh()
            else:
                self.selected = self.choices.get(value)
                self.status()
                self.target_tooltip()
                self.show_geometry()
        elif event == 'pick':
            self.picker.start()
            self.status(text('ui.picker_hint'))
        elif event == 'general-menu':
            popup_menu(self.window, self.window[event], [(text('ui.add_monitors_menu'), 'monitors'), (text('ui.import_profiles'), 'import')])
        elif event == 'restore':
            ref = self.require_window()
            self.controller.restore(ref)
            self.show_geometry()
            snapshot = self.controller.snapshots[ref.hwnd]
            matches = (geometry(ref.hwnd) == snapshot.geometry and
                       wg.GetWindowLong(ref.hwnd, wc.GWL_STYLE) & 0xffffffff == snapshot.style and
                       wg.GetWindowLong(ref.hwnd, wc.GWL_EXSTYLE) & 0xffffffff == snapshot.exstyle and
                       wg.GetWindowPlacement(ref.hwnd)[1] == snapshot.placement[1])
            self.status(text('ui.restore_failed') if not matches else '', error=not matches)
        elif event == 'manual':
            ref = self.require_window()
            edit_preset(Preset(text('ui.manual_name'), geometry(ref.hwnd)), lambda p: self.apply(p, ref), temporary=True,
                        current_style=wg.GetWindowLong(ref.hwnd, wc.GWL_STYLE) & 0xFFFFFFFF, metrics=self.metrics)
            self.show_geometry()
        elif event == 'new':
            edit_preset(Preset(text('ui.new_name'), self.screens[0], clear_bits=BORDERLESS_BITS),
                        lambda p: self.save([*self.presets, p]), metrics=self.metrics)
            self.rebuild()
        elif event in ('monitors', 'empty-monitors'):
            additions = default_presets(monitors(), desktop_geometry())
            additions = [p for p in additions if not any((p.geometry, p.set_bits, p.clear_bits) ==
                         (old.geometry, old.set_bits, old.clear_bits) for old in self.presets)]
            self.save([*self.presets, *additions])
            self.rebuild()
        elif event == 'import':
            path = sg.popup_get_file(text('ui.choose_profiles'), default_path=str(ROOT / 'profiles.ini'),
                                     file_types=((text('ui.ini'), '*.ini'),), no_window=True)
            if path:
                self.save([*self.presets, *import_profiles(path)])
                self.rebuild()
        elif isinstance(event, tuple):
            action, identity = event
            preset = next((p for p in self.presets if p.id == identity), None)
            if preset is None:
                return
            if action in ('apply', 'map', 'detail', 'mark'):
                if self.selected:
                    self.apply(preset)
            elif action == 'menu':
                popup_menu(self.window, self.window[event], [(text('ui.edit'), ('edit', identity)), (text('ui.delete'), ('delete', identity))])
            elif action == 'edit':
                edit_preset(preset, lambda p: self.save([p if old.id == identity else old for old in self.presets]), metrics=self.metrics)
                self.rebuild()
            elif action == 'delete':
                if sg.popup_yes_no(text('ui.delete_named', name=preset.name), title=text('ui.delete_title')) == 'Yes':
                    self.save([p for p in self.presets if p.id != identity])
                    self.rebuild()

    def run(self):
        try:
            self.build_window()
            while True:
                event, values = self.window.read(timeout=25 if self.picker.active else 250)
                if event == sg.WIN_CLOSED:
                    break
                try:
                    if event == DPI_CHANGED:
                        self.handle(event, values)
                        continue
                    if self.picker.active:
                        self.poll_picker()
                        continue
                    if event == sg.TIMEOUT_EVENT:
                        self.show_geometry()
                    else:
                        self.handle(event, values)
                except ERRORS as exc:
                    if self.picker.active:
                        self.picker.stop()
                    self.status(describe_error(exc), error=True)
                    self.show_geometry()
        finally:
            try:
                self.picker.stop()
            finally:
                self.controller.close()
                if self.window:
                    self.dpi_watcher.close()
                    self.window.close()

    def poll_picker(self):
        result = self.picker.poll()
        if result:
            kind, hwnd = result
            if kind == 'selected':
                self.selected = reference(hwnd)
                self.refresh()
            self.status()


def run():
    theme()
    try:
        Application(PresetStore(ROOT / 'presets.json')).run()
    except ERRORS as exc:
        error_message(exc)
