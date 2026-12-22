"""Small Tk customizations of ordinary PySimpleGUI controls; no custom input widgets."""

import tkinter as tk
import math
from tkinter import font as tkfont
from dataclasses import dataclass

import PySimpleGUI as sg

from . import native
from .presentation import Projection, intersection

BG, FIELD, BORDER = '#1D1D23', '#292930', '#42424C'
TEXT, MUTED, ACCENT, ACTIVE = '#F2F2F6', '#ADADBC', '#C5AAFF', '#332B44'
WARNING, ERROR = '#F9C786', '#FFA6AE'
DPI_CHANGED = '-DPI-CHANGED-'


class DpiWatcher:
    """Debounce native move/resize notifications; rebuild only in the event loop."""
    def __init__(self, window, metrics):
        self.window, self.metrics = window, metrics
        self.job = None
        self.pending = False
        window.TKroot.bind('<Configure>', self.configure, add='+')
        self.schedule()

    def configure(self, event):
        if event.widget == self.window.TKroot:
            self.schedule()

    def schedule(self):
        if self.job:
            self.window.TKroot.after_cancel(self.job)
        self.job = self.window.TKroot.after(100, self.check)

    def check(self):
        self.job = None
        # Tk's winfo_id is a child of the native top-level wrapper.
        hwnd = native.get_ancestor(self.window.TKroot.winfo_id(), 2)  # GA_ROOT
        dpi = native.get_window_dpi(hwnd)
        if dpi and dpi != round(self.metrics.scale * 96) and not self.pending:
            self.pending = True
            self.window.write_event_value(DPI_CHANGED, dpi)

    def close(self):
        if self.job:
            self.window.TKroot.after_cancel(self.job)
            self.job = None


@dataclass(frozen=True)
class Metrics:
    scale: float = 1

    @classmethod
    def system(cls):
        return cls(native.get_system_dpi()/96)

    def px(self, value):
        return max(1, round(value*self.scale))

    def font(self, size=14, bold=False, mono=False):
        return ('Consolas' if mono else 'Segoe UI', -self.px(size), 'bold' if bold else 'normal')


def theme():
    sg.theme_add_new('Borderless', {'BACKGROUND': BG, 'TEXT': TEXT, 'INPUT': FIELD,
                                  'TEXT_INPUT': TEXT, 'SCROLL': FIELD, 'BUTTON': (TEXT, BG),
                                  'PROGRESS': (ACCENT, FIELD), 'BORDER': 0, 'SLIDER_DEPTH': 0,
                                  'PROGRESS_DEPTH': 0})
    sg.theme('Borderless')


def button(text, key, **kwargs):
    return sg.Button(text, key=key, border_width=0, use_ttk_buttons=False,
                     mouseover_colors=(ACCENT, FIELD), pad=(0, 0), **kwargs)


def box(element, width, height, metrics, key=None, color=BG):
    return sg.Column([[element]], size=(metrics.px(width), metrics.px(height)),
                     key=key, background_color=color, pad=(0, 0), metadata='fixed-box')


def finish_controls(window, metrics):
    """Pixel sizes on containers; fonts use negative Tk sizes (physical pixels)."""
    for element in window.AllKeysDict.values():
        widget = element.Widget
        if widget is None:
            continue
        if element.metadata == 'fixed-box':
            widget.pack_propagate(False)
            frame = widget.TKFrame
            frame.pack_propagate(False)
            widget.canvas.bind('<Configure>', lambda e, fixed=widget:
                               fixed.canvas.itemconfigure(fixed.frame_id, width=e.width, height=e.height), add='+')
            for row in frame.winfo_children():
                row.pack_configure(fill='both', expand=True)
                children = row.winfo_children()
                if len(children) == 1:
                    children[0].pack_configure(fill='both', expand=True)
        if isinstance(element, sg.Button):
            widget.configure(highlightthickness=metrics.px(1), highlightbackground=BG,
                             highlightcolor=ACCENT, relief='flat', takefocus=True,
                             activeforeground=ACCENT, activebackground=FIELD, padx=metrics.px(7), pady=0)
            widget.bind('<Return>', lambda e, w=widget: (w.invoke(), 'break')[-1])
        elif isinstance(element, sg.Input):
            widget.configure(relief='flat', highlightthickness=metrics.px(1),
                             highlightbackground=BORDER, highlightcolor=ACCENT, insertbackground=TEXT)
        elif isinstance(element, sg.Text) and element.expand_x:
            widget.configure(wraplength=0)


def vector_button(element, kind, metrics, name):
    """Rasterize vector strokes at the current DPI for a native Tk button image."""
    widget = element.Widget
    size = metrics.px(24)
    image = tk.PhotoImage(master=widget, width=size, height=size)
    color = ACCENT if kind == 'pick' else TEXT
    for y in range(size):
        for x in range(size):
            vx, vy = (x+.5)*24/size, (y+.5)*24/size
            if kind == 'pick':
                stroke = (abs(math.hypot(vx-12, vy-12)-8) < .8 or
                          abs(vx-12) < .8 and (1 < vy < 8 or 16 < vy < 23) or
                          abs(vy-12) < .8 and (1 < vx < 8 or 16 < vx < 23))
            else:
                stroke = any(math.hypot(vx-cx, vy-12) < 1.4 for cx in (5, 12, 19))
            if stroke:
                image.put(color, (x, y))
    widget.configure(text=name, image=image, compound='none', width=size)
    widget._borderless_icon = image  # Tk does not retain Python image objects.
    return image


def ellipsis(text, widget, pixels):
    font = tkfont.Font(font=widget.cget('font'))
    if font.measure(text) <= pixels:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low+high+1)//2
        if font.measure(text[:middle]+'…') <= pixels:
            low = middle
        else:
            high = middle-1
    return text[:low]+'…'


def configure_scroll(column):
    frame = column.TKColFrame
    canvas = frame.canvas

    def scroll(first, last):
        column.vsb.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            column.vsb.pack_forget()
        elif not column.vsb.winfo_manager():
            column.vsb.pack(side='right', fill='y', before=canvas)

    canvas.configure(yscrollcommand=scroll)
    canvas.bind('<Configure>', lambda e: canvas.itemconfigure(frame.frame_id, width=e.width), add='+')
    frame.TKFrame.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')), add='+')


def graph_scene(graph, bounds, monitors, geometry=None, selected=None, mini=False):
    scene = (graph.CanvasSize, bounds, tuple(monitors), geometry, selected, mini)
    if getattr(graph, '_borderless_scene', None) == scene:
        return graph._borderless_projection
    graph.erase()
    width, height = graph.CanvasSize
    projection = Projection(bounds, width, height, padding=4 if mini else 7)
    graph.draw_rectangle(*projection.rect(bounds), line_color=BORDER, line_width=1)
    for i, monitor in enumerate(monitors):
        graph.draw_rectangle(*projection.rect(monitor), fill_color='#141419',
                             line_color=ACCENT if i == selected else '#777483', line_width=2 if i == selected else 1)
    if geometry is not None:
        clipped = intersection(geometry, bounds)
        if clipped.width and clipped.height:
            graph.draw_rectangle(*projection.rect(clipped), fill_color='#70578E', line_color=ACCENT, line_width=1)
    # Keep actual monitor edges visible even when the requested window spans them.
    for i, monitor in enumerate(monitors):
        graph.draw_rectangle(*projection.rect(monitor), line_color=ACCENT if i == selected else '#777483',
                             line_width=2 if i == selected else 1)
    graph._borderless_scene = scene
    graph._borderless_projection = projection
    return projection


def popup_menu(window, element, entries):
    menu = tk.Menu(window.TKroot, tearoff=False, bg=FIELD, fg=TEXT,
                   activebackground=ACTIVE, activeforeground=ACCENT, font=element.Widget.cget('font'))
    for label, key in entries:
        menu.add_command(label=label, command=lambda event=key: window.write_event_value(event, None))
    try:
        menu.tk_popup(element.Widget.winfo_rootx(), element.Widget.winfo_rooty()+element.Widget.winfo_height())
    finally:
        menu.grab_release()
