"""Shared modal editor: geometry, monitor preview and a per-bit STYLE draft."""

import PySimpleGUI as sg

from .presets import Geometry, STYLE_FLAGS
from .presentation import (StyleDraft, KEEP, SET, CLEAR, BARE, UNCHANGED, MANUAL,
                           centered, edited_preset, geometry_warning, monitor_index)
from .windows import desktop_geometry, monitors
from .widgets import (BG, FIELD, TEXT, MUTED, ACCENT, ACTIVE, WARNING, ERROR, Metrics,
                      theme, button, box, finish_controls, configure_scroll, graph_scene, DpiWatcher, DPI_CHANGED)
from .strings import text

OPERATIONS = (KEEP, SET, CLEAR)
OP_TIPS = (text('editor.keep'), text('editor.set_bit'), text('editor.clear_bit'))


class PresetEditor:
    def __init__(self, preset, commit, temporary=False, current_style=None, metrics=None):
        self.original, self.commit, self.temporary = preset, commit, temporary
        self.current_style = current_style
        self.metrics = metrics or Metrics.system()
        self.draft = StyleDraft(preset)
        self.monitors, self.desktop = monitors(), desktop_geometry()
        self.monitor = monitor_index(preset.geometry, self.monitors)
        self.changed_only = False
        self.query = ''
        self.window = None
        self.visible_flags = list(STYLE_FLAGS)

    def layout(self):
        m = self.metrics
        g = self.original.geometry
        label = lambda text: sg.Text(text, font=m.font(13), text_color=MUTED, pad=(0, 0))

        def field(name, title, value):
            return sg.Column([[label(title)], [sg.Input(str(value), key=name, size=(8, 1),
                             enable_events=True, font=m.font(14, mono=True), expand_x=True, pad=(0, m.px(4)))]],
                             pad=((0, m.px(8)) if name in ('width', 'x') else (0, 0), 0), expand_x=True)

        numbers = sg.Column([[field('width', text('editor.width'), g.width), field('height', text('editor.height'), g.height)],
                             [field('x', 'X', g.x), field('y', 'Y', g.y)]], pad=(0, 0), expand_x=True)
        graph = sg.Graph((m.px(190), m.px(90)), (0, m.px(90)), (m.px(190), 0),
                         key='preview', enable_events=True, background_color='#141419', pad=(0, 0),
                         tooltip=text('editor.virtual_screen_tooltip', width=self.desktop.width, height=self.desktop.height,
                                      x=self.desktop.x, y=self.desktop.y))
        preview = sg.Column([[graph], [sg.Combo([self.monitor_label(i) for i in range(len(self.monitors))],
                            default_value=self.monitor_label(self.monitor), readonly=True, key='monitor',
                            enable_events=True, size=(23, 1), font=m.font(12), pad=(0, m.px(5)),
                            tooltip=text('editor.monitor_tooltip'))]], pad=(m.px(12), 0))
        rows = []
        for flag in STYLE_FLAGS:
            names = flag.name.split(' / ')
            tip = flag.tooltip
            if self.current_style is not None:
                tip += text('editor.current') + text('editor.set' if self.current_style & flag.bit else 'editor.cleared')
            name = sg.Text('\n'.join(names), key=('flag-name', flag.bit), font=m.font(12, mono=True),
                           text_color=MUTED, tooltip=tip, pad=(0, 0), expand_x=True)
            height = 38 if len(names) > 1 else 32
            cells = [box(name, 226, height, m)]
            for operation in OPERATIONS:
                radio = sg.Radio('', group_id=f'bit-{flag.bit}', default=self.draft.operations[flag.bit] == operation,
                                 key=('flag', flag.bit, operation), enable_events=True, tooltip=OP_TIPS[operation],
                                 background_color=BG, text_color=ACCENT, circle_color=FIELD, font=m.font(13), pad=(0, 0))
                cells.append(box(radio, 74, height, m))
            row = sg.Column([cells], key=('flag-row', flag.bit), pad=(0, 0))
            rows.append([sg.pin(row)])
        legend = [box(sg.Text(title, font=m.font(11), justification='left' if i == 0 else 'center',
                             pad=(0, 0), expand_x=True, text_color=MUTED), width, 27, m)
                  for i, (title, width) in enumerate(zip((text('editor.legend_flag'), text('editor.keep_short'),
                                                          text('editor.set_short'), text('editor.clear_short')),
                                                         (226, 74, 74, 74)))]
        flags_panel = sg.Column([
            [sg.Text(text('editor.search'), font=m.font(12), text_color=MUTED, pad=((0, m.px(6)), 0)),
             sg.Input('', key='search', enable_events=True, size=(16, 1), expand_x=True,
                      tooltip=text('editor.search_tooltip'), pad=(0, 0)),
             button(text('editor.changed'), 'changed', tooltip=text('editor.changed_tooltip'))],
            legend,
            [sg.Column(rows, key='flags-scroll', size=(m.px(466), m.px(210)), scrollable=True,
                       vertical_scroll_only=True, pad=(0, 0), sbar_width=m.px(12))],
            [sg.pin(sg.Text(text('editor.no_flags'), key='empty-flags', text_color=MUTED, visible=False, pad=(0, 0)))],
            [sg.Text(text('editor.caption_note'), text_color=MUTED, font=m.font(11), pad=(0, m.px(5)))],
        ], key='advanced', visible=self.draft.mode == MANUAL, pad=(0, 0))
        name_row = sg.Column([[label(text('editor.name'))], [sg.Input(self.original.name, key='name', expand_x=True,
                            size=(40, 1), pad=(0, m.px(4)))]], visible=not self.temporary, pad=(0, 0), expand_x=True)
        return [
            [sg.pin(name_row, expand_x=True)],
            [numbers, preview],
            [button(text('editor.fit'), 'fit', button_color=(ACCENT, ACTIVE)),
             button(text('editor.center'), 'center', button_color=(ACCENT, ACTIVE))],
            [sg.pin(sg.Text('', key='warning', size=(1, 2), expand_x=True, font=m.font(12), text_color=WARNING,
                            visible=False, pad=(0, m.px(5))))],
            [sg.Text(text('editor.window_style'), font=m.font(14, True), pad=(0, m.px(4)))],
            [box(button(title, ('mode', mode), expand_x=True), 156, 34, m)
             for title, mode in ((text('editor.mode_bare'), BARE), (text('editor.mode_unchanged'), UNCHANGED),
                                 (text('editor.mode_manual'), MANUAL))],
            [sg.Text('', key='hint', size=(1, 2), expand_x=True, text_color=MUTED, font=m.font(12), pad=(0, m.px(4)))],
            [sg.pin(flags_panel)],
            [sg.pin(sg.Text('', key='error', text_color=ERROR, size=(1, 2), expand_x=True, visible=False, pad=(0, 0)))],
            [sg.Push(), button(text('editor.cancel'), 'cancel'), button(text('editor.apply' if self.temporary else 'editor.save'), 'ok',
                                                         button_color=(BG, ACCENT))],
        ]

    def monitor_label(self, index):
        g = self.monitors[index]
        return text('editor.monitor_label', index=index+1, width=g.width, height=g.height)

    def build(self, hidden=False, location=None):
        theme()
        self.hidden = hidden
        m = self.metrics
        self.window = sg.Window(text('editor.manual_title' if self.temporary else 'editor.title'), self.layout(),
                                modal=True, finalize=True, font=m.font(), margins=(m.px(20), m.px(16)),
                                element_padding=(0, m.px(4)), alpha_channel=0 if hidden else 1,
                                location=location or (None, None))
        self.window.bind('<Escape>', 'cancel')
        finish_controls(self.window, m)
        for key in ('hint', 'warning', 'error'):
            self.window[key].Widget.configure(wraplength=m.px(466))
        configure_scroll(self.window['flags-scroll'])
        for flag in STYLE_FLAGS:
            for operation in OPERATIONS:
                widget = self.window[('flag', flag.bit, operation)].Widget
                widget.configure(takefocus=True, anchor='center', highlightthickness=m.px(1),
                                 highlightcolor=ACCENT, highlightbackground=BG, padx=0, pady=0, width=0)
                for key, offset in (('<Right>', 1), ('<Down>', 1), ('<Left>', -1), ('<Up>', -1)):
                    widget.bind(key, lambda e, bit=flag.bit, op=operation, step=offset: self.radio_arrow(bit, op, step))
        self.window['search'].Widget.configure(takefocus=True)
        self.window['preview'].Widget.configure(takefocus=True, highlightthickness=m.px(1), highlightcolor=ACCENT)
        for key, step in (('<Left>', -1), ('<Up>', -1), ('<Right>', 1), ('<Down>', 1)):
            self.window['preview'].Widget.bind(key, lambda e, direction=step: self.cycle_monitor(direction))
        self.refresh_mode()
        self.preview()
        self.resize()
        self.window['width' if self.temporary else 'name'].set_focus()
        self.dpi_watcher = DpiWatcher(self.window, m)
        return self.window

    def change_dpi(self, dpi):
        # Keep raw strings, including incomplete input such as '-' or an empty field.
        fields = {key: self.window[key].get() for key in ('name', 'x', 'y', 'width', 'height', 'search')}
        focus = self.window.find_element_with_focus()
        focus_key = focus.Key if focus else None
        scroll = self.window['flags-scroll'].TKColFrame.canvas.yview()[0]
        error = self.window['error'].get() if self.window['error'].visible else ''
        location = self.window.current_location()
        self.dpi_watcher.close()
        self.window.close()
        self.metrics = Metrics(dpi / 96)
        self.build(hidden=self.hidden, location=location)
        for key, value in fields.items():
            self.window[key].update(value)
        self.window['monitor'].update(self.monitor_label(self.monitor))
        self.window['error'].update(error, visible=bool(error))
        self.preview()
        self.resize()
        self.window['flags-scroll'].TKColFrame.canvas.yview_moveto(scroll)
        if focus_key is not None:
            self.window[focus_key].set_focus()

    def radio_arrow(self, bit, operation, step):
        target = self.window[('flag', bit, (operation+step) % 3)].Widget
        target.focus_set()
        target.invoke()
        return 'break'

    def cycle_monitor(self, step):
        self.monitor = (self.monitor+step) % len(self.monitors)
        self.window['monitor'].update(self.monitor_label(self.monitor))
        self.preview()
        return 'break'

    def geometry(self):
        try:
            return Geometry(*(int(self.window[key].get()) for key in ('x', 'y', 'width', 'height')))
        except (ValueError, TypeError) as exc:
            raise ValueError(text('editor.bad_geometry')) from exc

    def dimensions(self):
        try:
            g = Geometry(0, 0, int(self.window['width'].get()), int(self.window['height'].get()))
            g.validate(self.desktop)
            return g
        except (ValueError, TypeError) as exc:
            raise ValueError(text('editor.bad_dimensions')) from exc

    def preview(self):
        g = None
        warning = ''
        try:
            g = self.geometry()
            g.validate(self.desktop)
            warning = geometry_warning(g, self.monitors)
        except ValueError as exc:
            warning = str(exc)
            g = None
        self.projection = graph_scene(self.window['preview'], self.desktop, self.monitors, g, self.monitor)
        changed_visibility = bool(warning) != self.window['warning'].visible
        self.window['warning'].update(warning, visible=bool(warning))
        try:
            self.dimensions()
            can_center = True
        except ValueError:
            can_center = False
        self.window['center'].update(disabled=not can_center)
        if changed_visibility:
            self.resize()

    def filter_flags(self, moved_bit=None):
        old = self.visible_flags
        self.visible_flags = self.draft.visible_flags(self.query, self.changed_only)
        visible = {f.bit for f in self.visible_flags}
        focus_will_hide = moved_bit is not None and moved_bit not in visible
        for flag in STYLE_FLAGS:
            self.window[('flag-row', flag.bit)].update(visible=flag.bit in visible)
            self.window[('flag-name', flag.bit)].update(text_color=ACCENT if self.draft.operations[flag.bit] != KEEP else MUTED)
        self.window['empty-flags'].update(visible=not visible)
        self.window['changed'].update(button_color=(ACCENT, ACTIVE) if self.changed_only else (MUTED, BG))
        self.window.refresh()
        self.window['flags-scroll'].contents_changed()
        if focus_will_hide:
            indices = [f.bit for f in old]
            position = indices.index(moved_bit) if moved_bit in indices else 0
            near = indices[position+1:] + list(reversed(indices[:position]))
            bit = next((b for b in near if b in visible), None)
            target = self.window[('flag', bit, self.draft.operations[bit])] if bit else self.window['changed']
            target.set_focus()

    def refresh_mode(self):
        for mode in (BARE, UNCHANGED, MANUAL):
            self.window[('mode', mode)].update(button_color=(TEXT, ACTIVE) if self.draft.mode == mode else (MUTED, BG))
        self.window['advanced'].update(visible=self.draft.mode == MANUAL)
        hint = {BARE: text('editor.mode_hint_bare'),
                UNCHANGED: text('editor.mode_hint_unchanged'),
                MANUAL: text('editor.mode_hint_manual', count=self.draft.count)}[self.draft.mode]
        self.window['hint'].update(hint)
        self.filter_flags()

    def resize(self):
        root = self.window.TKroot
        self.window.refresh()
        panel = self.window['flags-scroll'].TKColFrame.canvas
        # Reserve all non-scrolling controls and the native title bar first.
        available = root.winfo_screenheight() - self.metrics.px(100)
        if self.draft.mode == MANUAL:
            fixed = root.winfo_reqheight() - panel.winfo_height()
            height = max(self.metrics.px(48), min(self.metrics.px(210), available-fixed))
            panel.configure(height=height)
        self.window.refresh()
        self.window.set_size((max(self.metrics.px(510), root.winfo_reqwidth()), root.winfo_reqheight()))
        self.window['flags-scroll'].contents_changed()

    def handle(self, event, values):
        if event == DPI_CHANGED:
            self.change_dpi(values[event])
        elif event in ('x', 'y', 'width', 'height'):
            self.preview()
        elif event == 'monitor':
            self.monitor = [self.monitor_label(i) for i in range(len(self.monitors))].index(values['monitor'])
            self.preview()
        elif event == 'preview':
            x, y = self.projection.unproject(*values['preview'])
            for i, g in enumerate(self.monitors):
                if g.x <= x < g.x+g.width and g.y <= y < g.y+g.height:
                    self.monitor = i
                    self.window['monitor'].update(self.monitor_label(i))
                    self.preview()
                    break
        elif event in ('fit', 'center'):
            g = self.monitors[self.monitor] if event == 'fit' else centered(self.dimensions(), self.monitors[self.monitor])
            for key in (('x', 'y', 'width', 'height') if event == 'fit' else ('x', 'y')):
                self.window[key].update(str(getattr(g, key)))
            self.preview()
        elif event == 'search':
            self.query = values['search']
            self.filter_flags()
        elif event == 'changed':
            self.changed_only = not self.changed_only
            self.filter_flags()
        elif isinstance(event, tuple) and event[0] == 'mode':
            self.draft.mode = event[1]
            self.refresh_mode()
            self.resize()
        elif isinstance(event, tuple) and event[0] == 'flag':
            _, bit, operation = event
            self.draft.operations[bit] = operation
            self.window['hint'].update(text('editor.mode_hint_manual_count', count=self.draft.count))
            self.filter_flags(moved_bit=bit)
        elif event == 'ok':
            g = self.geometry()
            g.validate(desktop_geometry())
            result = edited_preset(self.original, self.original.name if self.temporary else values['name'], g, self.draft)
            self.commit(result)
            return True
        return False

    def run(self):
        from .ui import ERRORS, describe_error
        try:
            self.build()
            while True:
                event, values = self.window.read()
                if event in (sg.WIN_CLOSED, 'cancel'):
                    break
                try:
                    if self.handle(event, values):
                        break
                except ERRORS as exc:
                    self.window['error'].update(describe_error(exc), visible=True)
                    self.resize()
        finally:
            if self.window:
                self.dpi_watcher.close()
                self.window.close()


def edit_preset(preset, commit, temporary=False, current_style=None, metrics=None):
    PresetEditor(preset, commit, temporary, current_style, metrics).run()
