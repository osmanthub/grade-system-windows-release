"""Wheel and drag routing for the Windows Tk interface."""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk


class PageScroll:
    NOTCH = 120
    LINE = 24

    def __init__(self, root):
        self.root = root
        self._tag = f'GradeScroll{id(self)}'
        self._remainder = {}
        self._drag = self._pan = None
        self.touch = None
        if sys.platform == 'win32':
            from windows_touch import WindowsPan
            try:
                self.touch = WindowsPan(self.pan, self._horizontal)
            except (AttributeError, OSError):
                # Mouse-compatible touch drivers can still drag a page.
                pass
        for event, callback in (('<MouseWheel>', self._wheel),
                                ('<ButtonPress-1>', self._press),
                                ('<B1-Motion>', self._motion),
                                ('<ButtonRelease-1>', self._release),
                                ('<ButtonPress-2>', self._press),
                                ('<B2-Motion>', self._motion),
                                ('<ButtonRelease-2>', self._release)):
            root.bind_class(self._tag, event, callback)
        self.watch(root)
        self._timer = None
        self._closed = False
        if self.touch:
            self._timer = root.after(15, self._drain)

    def _drain(self):
        self._timer = None
        try:
            self.touch.drain()
        finally:
            if not self._closed:
                self._timer = self.root.after(15, self._drain)

    def close(self):
        self._closed = True
        if self._timer:
            self.root.after_cancel(self._timer)
            self._timer = None
        if self.touch:
            self.touch.pending.clear()

    def watch(self, window):
        # Catch wheel messages addressed to the toplevel, and watch newly
        # mapped children (cell editors and tables are created dynamically).
        window.bind('<Map>', self._mapped, add='+')
        self._tag_widget(window)

    def _mapped(self, event):
        if isinstance(event.widget, tk.Misc):
            self._tag_widget(event.widget)

    def _tag_widget(self, w):
        tags = w.bindtags()
        if self._tag not in tags:
            # Run before the default Text/Treeview/Combobox handlers to avoid
            # double scrolling and wheel-induced changes to closed selectors.
            w.bindtags((self._tag, *tags))
            if self.touch and not isinstance(w, (tk.Scrollbar, ttk.Scrollbar)):
                self.touch.attach(w)

    def _views(self, widget):
        seen = set()
        while widget and not isinstance(widget, (tk.Tk, tk.Toplevel)):
            target = getattr(widget, '_vertical_view', None)
            if target is None and isinstance(widget, (ttk.Treeview, tk.Text, tk.Canvas)):
                target = widget
            if target is not None and target not in seen and target.winfo_viewable():
                seen.add(target)
                yield target
            widget = widget.master
        # Over the title, toolbar or tab strip use the current page. An
        # independent dialog never moves the report behind it.
        if not seen and widget is self.root and self.root.notebook.select():
            page = self.root.nametowidget(self.root.notebook.select())
            target = getattr(page, '_vertical_view', None)
            if target is not None and target.winfo_viewable():
                yield target

    def _steps(self, target, amount, source, axis):
        # Keep sub-notch motion from precision touchpads. Treeview moves by
        # whole rows vertically, and by pixels horizontally.
        rows = axis == 'y' and isinstance(target, ttk.Treeview)
        if source == 'wheel':
            scale = 3 if rows else 3 * self.LINE
            divisor = self.NOTCH
        else:
            scale = divisor = 1
            if rows:
                style = target.cget('style') or 'Treeview'
                divisor = max(1, int(ttk.Style(target).lookup(style, 'rowheight') or self.LINE))
        last, kind, rest = self._remainder.get(axis, (None, None, 0))
        if last is not target or kind != source or rest * amount < 0:
            rest = 0
        total = rest + amount * scale
        steps = int(total / divisor)
        self._remainder[axis] = target, source, total - steps * divisor
        return steps

    def _scroll(self, widget, dx, dy, source):
        if not widget.winfo_exists() or not widget.winfo_viewable():
            return
        targets = list(self._views(widget))
        for axis, amount in (('y', dy), ('x', dx)):
            if not amount:
                continue
            for target in targets:
                if not target.winfo_exists() or not target.winfo_viewable():
                    continue
                if axis == 'x' and isinstance(target, tk.Text):
                    continue  # these editors wrap text
                view = target.yview if axis == 'y' else target.xview
                bounds = view()
                if not bounds or (bounds[0] <= 0 if amount < 0 else bounds[1] >= 1):
                    continue
                steps = self._steps(target, amount, source, axis)
                if not steps:
                    break
                if isinstance(target, ttk.Treeview):
                    # Never leave a placed cell editor hovering over a different
                    # student's mark, even if the wheel targets the frozen column.
                    if getattr(target, '_entry', None) is not None:
                        target._destroy_entry(commit=True)
                        if not target.winfo_exists() or not target.winfo_viewable():
                            break
                    view('scroll', steps, 'units')
                elif isinstance(target, tk.Text):
                    target.yview_scroll(steps, 'pixels')
                else:
                    region = target.tk.splitlist(target.cget('scrollregion'))
                    if len(region) != 4:
                        continue
                    i = 1 if axis == 'y' else 0
                    span = float(region[i+2]) - float(region[i])
                    if span <= 0:
                        continue
                    view('moveto', bounds[0] + steps / span)
                if view() != bounds:
                    break

    def _route(self, w, x, y, dx, dy):
        try:
            # On Windows the keyboard focus may receive a wheel event whose
            # actual destination is the control under the pointer.
            if not w.winfo_exists():
                return
            hovered = w.winfo_containing(x, y)
            if hovered is not None:
                if hovered.winfo_toplevel() != w.winfo_toplevel():
                    return
                w = hovered
            grab = w.grab_current()
            if grab is not None and grab.winfo_toplevel() != w.winfo_toplevel():
                return
        except (KeyError, tk.TclError):  # Tcl-only combobox dropdown
            return
        self._scroll(w, dx, dy, 'wheel')

    def _wheel(self, event):
        dx, dy = (-event.delta, 0) if event.state & 1 else (0, -event.delta)
        self._route(event.widget, event.x_root, event.y_root, dx, dy)
        return 'break'

    def _horizontal(self, widget, x, y, delta):
        self._route(widget, x, y, delta, 0)

    def _press(self, event):
        self._drag = None
        # Left drag is only for blank areas and the PDF. Middle drag lets
        # mouse users pan the grade grid without selecting or editing a row.
        if isinstance(event.widget, (tk.Canvas, tk.Frame, tk.Label, ttk.Frame,
                                     ttk.Label, ttk.Labelframe)) or (
                event.num == 2 and isinstance(event.widget, ttk.Treeview)):
            self._drag = event.widget, event.x_root, event.y_root
            self._remainder.clear()
            if event.num == 2:
                return 'break'

    def _motion(self, event):
        if self._drag and event.widget is self._drag[0]:
            w, x, y = self._drag
            self._drag = w, event.x_root, event.y_root
            self._scroll(w, x - event.x_root, y - event.y_root, 'drag')
            return 'break'

    def _release(self, event):
        self._drag = None

    def pan(self, widget, x, y, begin, end):
        """Keep the destination fixed while the finger crosses other controls."""
        self._drag = None
        if begin or self._pan is None:
            # A floating cell editor can be destroyed on the very first move.
            if isinstance(widget.master, ttk.Treeview):
                widget = widget.master
            self._pan = widget, x, y
            self._remainder.clear()
        origin, previous_x, previous_y = self._pan
        self._pan = None if end else (origin, x, y)
        self._scroll(origin, previous_x - x, previous_y - y, 'touch')
