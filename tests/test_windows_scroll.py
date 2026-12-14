"""Windows Tk wheel regressions using screen coordinates and fictional data.

No physical mouse position, user files or hardware touch devices are needed.
These tests exercise the widget bindings through event_generate, not router methods.
"""
import copy
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


@unittest.skipUnless(sys.platform == 'win32', 'Windows Tk event routing test')
class WindowsScrollTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from windows_app import GradeWindowsApp
        self.tk = tk
        self.scratch = tempfile.TemporaryDirectory(prefix='grade-scroll-')
        self.addCleanup(self.scratch.cleanup)
        env = patch.dict(os.environ, {'APPDATA': self.scratch.name})
        env.start()
        self.addCleanup(env.stop)
        for name in ('showinfo', 'showwarning', 'showerror', 'askyesno', 'askokcancel'):
            blocker = patch('tkinter.messagebox.' + name,
                            side_effect=AssertionError('Unexpected modal dialog: ' + name))
            blocker.start()
            self.addCleanup(blocker.stop)
        self.app = GradeWindowsApp()
        self.addCleanup(self.app.destroy)
        self.errors = []
        self.app.report_callback_exception = lambda kind, value, trace: self.errors.append(str(value))
        self.app.minsize(900, 520)
        self.app.geometry('1080x620+20+20')
        self.app.apply_config_dict(self.config())
        self.app.update()

    def tearDown(self):
        self.assertEqual(self.errors, [], 'A Tk callback raised an exception')

    def config(self, count=80):
        return dict(
            course_name='滚动试验课程', class_name='模拟一班', term='模拟学期',
            student_count=count, usual_weight=.3, final_weight=.7,
            output_dir=self.scratch.name,
            question_types=[dict(name='计算题', count=3, points='20、30、50')],
            knowledge_points=[], target_points=[dict(name='目标一', question_ids='Q1-Q3')],
            statistics_sections=['overview', 'question'],
            report_info=dict(teacher='示例教师', threshold='0.650'),
            students=[dict(student_id=f'S{i:03}', name=f'示例学生{i}', gender='女',
                           usual='80', scores=['16', '24', '40'], enrollment='正常')
                      for i in range(count)])

    def select_page(self, index):
        self.app.notebook.select(index)
        self.app.update()
        return self.app.nametowidget(self.app.notebook.select())

    def page_canvas(self, index):
        page = self.select_page(index)
        canvases = [widget for widget in page.winfo_children()
                    if isinstance(widget, self.tk.Canvas)]
        self.assertEqual(len(canvases), 1)
        canvas = canvases[0]
        canvas.yview_moveto(0)
        self.app.update()
        self.assertLess(canvas.yview()[1], 1, 'Fixture needs a vertically overflowing page')
        return canvas

    def descendants(self, parent):
        for widget in parent.winfo_children():
            yield widget
            yield from self.descendants(widget)

    def visible_point(self, widget):
        """Find a point inside the widget and every clipping ancestor."""
        left = widget.winfo_rootx()
        top = widget.winfo_rooty()
        right = left + widget.winfo_width()
        bottom = top + widget.winfo_height()
        parent = widget.master
        while parent is not None:
            left = max(left, parent.winfo_rootx())
            top = max(top, parent.winfo_rooty())
            right = min(right, parent.winfo_rootx() + parent.winfo_width())
            bottom = min(bottom, parent.winfo_rooty() + parent.winfo_height())
            parent = parent.master
        self.assertGreater(right - left, 4, f'{widget} is horizontally clipped')
        self.assertGreater(bottom - top, 4, f'{widget} is vertically clipped')
        return (left + right) // 2, (top + bottom) // 2

    def wheel(self, under_pointer, delta=-120, *, source=None, state=0):
        """Send the event through Tk with an explicit location, without moving the mouse."""
        rootx, rooty = self.visible_point(under_pointer)
        source = source if source is not None else under_pointer
        source.event_generate('<MouseWheel>', delta=delta, state=state,
                              x=rootx - source.winfo_rootx(),
                              y=rooty - source.winfo_rooty(),
                              rootx=rootx, rooty=rooty, when='now')
        self.app.update()

    def reveal(self, canvas, widget):
        self.app.update()
        region = [float(value) for value in self.app.tk.splitlist(canvas['scrollregion'])]
        y = widget.winfo_rooty() - canvas.winfo_rooty() + canvas.canvasy(0)
        canvas.yview_moveto(max(0, y - 40) / max(1, region[3] - region[1]))
        self.app.update()
        self.visible_point(widget)

    def test_basic_settings_child_entry_scrolls_page_without_changing_values(self):
        canvas = self.page_canvas(0)
        entries = [w for w in self.descendants(canvas) if w.winfo_class() == 'TEntry']
        self.assertTrue(entries)
        entry = entries[0]
        before = copy.deepcopy(self.app._build_config(True))
        old_position = canvas.yview()[0]
        self.wheel(entry)
        self.assertGreater(canvas.yview()[0], old_position)
        self.assertEqual(self.app._build_config(True), before)

    def test_question_table_without_overflow_passes_wheel_to_page(self):
        canvas = self.page_canvas(1)
        tree = self.app.question_type_table
        self.assertEqual(tree.yview(), (0., 1.))
        old_position = canvas.yview()[0]
        self.wheel(tree)
        self.assertGreater(canvas.yview()[0], old_position)
        self.assertEqual(tree.yview(), (0., 1.))

    def test_coordinates_choose_page_under_pointer_even_if_event_source_is_elsewhere(self):
        inactive_canvas = self.page_canvas(0)
        inactive_position = inactive_canvas.yview()
        canvas = self.page_canvas(1)
        old_position = canvas.yview()[0]
        self.wheel(self.app.question_type_table, source=self.app)
        self.assertGreater(canvas.yview()[0], old_position)
        self.assertEqual(inactive_canvas.yview(), inactive_position)

    def test_small_touchpad_deltas_accumulate_in_page(self):
        canvas = self.page_canvas(0)
        before = canvas.yview()[0]
        for _ in range(4):
            self.wheel(canvas, delta=-30)
        after = canvas.yview()[0]
        self.assertGreater(after, before, 'Four small deltas must not be discarded')
        for _ in range(4):
            self.wheel(canvas, delta=30)
        self.assertLess(canvas.yview()[0], after)

    def test_nested_text_scrolls_itself_then_parent_at_bottom(self):
        canvas = self.page_canvas(4)
        editor = self.app.report_editors['loss_analysis']
        editor.insert('1.0', '\n'.join(f'模拟分析第 {n} 行' for n in range(70)))
        self.reveal(canvas, editor)
        editor.yview_moveto(0)
        self.app.update()
        page_before = canvas.yview()[0]
        self.wheel(editor)
        self.assertGreater(editor.yview()[0], 0)
        self.assertAlmostEqual(canvas.yview()[0], page_before, places=7)
        editor.yview_moveto(1)
        self.app.update()
        text_before = editor.yview()
        self.wheel(editor)
        self.assertGreater(canvas.yview()[0], page_before)
        self.assertEqual(editor.yview(), text_before)

    def test_nested_text_at_top_passes_upward_to_parent(self):
        canvas = self.page_canvas(4)
        editor = self.app.report_editors['loss_analysis']
        editor.insert('1.0', '\n'.join(f'模拟分析第 {n} 行' for n in range(40)))
        self.reveal(canvas, editor)
        editor.yview_moveto(0)
        self.app.update()
        before = canvas.yview()[0]
        self.assertGreater(before, 0)
        self.wheel(editor, delta=120)
        self.assertLess(canvas.yview()[0], before)
        self.assertEqual(editor.yview()[0], 0)

    def test_student_table_regular_wheel_preserves_selection_and_scores(self):
        self.select_page(2)
        tree = self.app.student_table
        tree.selection_set('0')
        tree.yview_moveto(0)
        before = copy.deepcopy(self.app._build_config(True))
        self.wheel(tree)
        self.assertGreater(tree.yview()[0], 0)
        self.assertEqual(tree.selection(), ('0',))
        self.assertEqual(self.app._build_config(True), before)

    def test_frozen_class_column_small_deltas_scroll_both_tables_once(self):
        self.select_page(2)
        self.app.entry_scope.set('all')
        self.app.entry_scope_changed()
        self.app.update()
        frozen = self.app.frozen_class_table
        tree = self.app.student_table
        self.assertIsNotNone(frozen)
        for _ in range(4):
            self.wheel(frozen, delta=-30)
        self.assertGreater(tree.yview()[0], 0)
        self.assertAlmostEqual(frozen.yview()[0], tree.yview()[0], places=7)
        self.assertAlmostEqual(frozen.yview()[1], tree.yview()[1], places=7)
        before = tree.yview()[0]
        self.wheel(tree, delta=-120)
        self.assertGreater(tree.yview()[0], before)
        self.assertAlmostEqual(frozen.yview()[0], tree.yview()[0], places=7)
        tree.yview_moveto(0)
        self.app.update()
        self.wheel(frozen, delta=-120)
        through_frozen = tree.yview()[0]
        tree.yview_moveto(0)
        self.app.update()
        self.wheel(tree, delta=-120)
        self.assertAlmostEqual(tree.yview()[0], through_frozen, places=7,
                               msg='Frozen column must route each wheel event only once')

    def test_closed_combobox_wheel_preserves_class_and_display_scale(self):
        self.app.add_teaching_class('模拟二班')
        self.select_page(2)
        current_class = self.app.active_class_id
        self.wheel(self.app.class_combo, delta=120)
        self.assertEqual(self.app.active_class_id, current_class)
        self.assertEqual(self.app.class_combo.get(), '模拟二班')
        choices = [w for w in self.descendants(self.app.nametowidget(self.app.notebook.select()))
                   if w.winfo_class() == 'TCombobox' and tuple(w['values']) == ('紧凑', '标准', '放大')]
        self.assertEqual(len(choices), 1)
        before = self.app.entry_scale.get()
        self.wheel(choices[0], delta=-120)
        self.assertEqual(self.app.entry_scale.get(), before)

    def test_statistics_width_preview_scrolls_without_changing_report_or_page(self):
        self.select_page(3)
        self.app.stats_zoom.set('适合宽度')
        self.app.render_statistics_page()
        self.app.update()
        canvas = self.app.statistics_canvas
        canvas.yview_moveto(0)
        self.assertLess(canvas.yview()[1], 1)
        before = self.app.statistics_data
        index = self.app.stats_page
        for _ in range(4):
            self.wheel(canvas, delta=-30)
        self.assertGreater(canvas.yview()[0], 0)
        self.assertEqual(self.app.stats_page, index)
        self.assertEqual(self.app.statistics_data, before)
        self.app.stats_zoom.set('整页')
        self.app.render_statistics_page()
        canvas.yview_moveto(0)
        self.app.update()
        start = canvas.yview()
        self.wheel(canvas)
        self.assertGreater(canvas.yview()[0], start[0])
        for _ in range(15):
            self.wheel(canvas)
        self.assertEqual(self.app.stats_page, 1)
        self.assertEqual(self.app.statistics_page_menu.current(), 1)
        self.app.previous_button.invoke()
        self.app.update()
        self.assertEqual(self.app.stats_page, 0)
        self.assertAlmostEqual(canvas.yview()[0], 0)
        self.assertEqual(self.app.statistics_data, before)

    def test_midpage_across_page_gap_and_jump(self):
        page = self.select_page(3)
        app = self.app
        app.render_statistics_page()
        self.app.update()
        c = app.statistics_canvas
        seam = app.statistics_layout[1]['top']
        y = seam - c.winfo_height() // 2
        c.yview_moveto(y / app.statistics_total_height)
        self.app.update()
        self.assertLess(c.canvasy(0), seam)
        self.assertGreater(c.canvasy(c.winfo_height()), seam)
        self.assertTrue({0, 1}.issubset(app.statistics_images))
        app.statistics_page_menu.current(1)
        app.statistics_page_menu.event_generate('<<ComboboxSelected>>')
        app.update()
        self.assertEqual(app.stats_page, 1)
        self.assertLess(abs(c.canvasy(0) - (seam - 12)), 2)

    def test_roll_while_editing_persists_to_correct_student(self):
        self.select_page(2)
        c = self.app
        table = c.student_table
        table.start_edit('0', 'usual')
        self.app.update()
        editor = table._entry
        self.assertIsNotNone(editor)
        editor.delete(0, 'end')
        editor.insert(0, '93')
        self.wheel(editor)
        self.assertIsNone(table._entry)
        self.assertGreater(table.yview()[0], 0)
        self.assertEqual(c.students[0].usual, '93')
        self.assertTrue(c.save_autosaved_draft())
        c.students[0].usual = '11'
        c.restore_autosaved_draft()
        c.update()
        self.assertEqual([(s.student_id,s.usual) for s in c.students[:2]],
                         [('S000','93'),('S001','80')])

    def test_shift_wheel_native_horizontal_and_diagonal_middle_drag(self):
        import ctypes
        from ctypes import wintypes
        self.select_page(2)
        t = self.app.student_table
        t.column('name',width=1500,stretch=False)
        self.app.update()
        t.xview_moveto(0)
        self.wheel(t, state=1)
        self.assertGreater(t.xview()[0], 0)
        self.assertEqual(t.yview()[0], 0)
        x, y = self.visible_point(t)
        first = t.xview()[0]
        send = ctypes.windll.user32.SendMessageW
        send.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        send.restype = ctypes.c_ssize_t
        send(t.winfo_id(), 0x020e, 120 << 16, (y << 16) | (x & 0xffff))
        time.sleep(.03)
        self.app.update()
        self.assertGreater(t.xview()[0],first)
        first = t.xview()[0]
        t.event_generate('<ButtonPress-2>', x=180, y=150)
        t.event_generate('<B2-Motion>', x=100, y=60)
        t.event_generate('<ButtonRelease-2>', x=100, y=60)
        self.app.update()
        self.assertGreater(t.xview()[0], first)
        self.assertGreater(t.yview()[0], 0)

    def test_drag_blank_canvas_and_preserve_edit_selection(self):
        c = self.page_canvas(0)
        c.event_generate('<ButtonPress-1>', x=3, y=125)
        c.event_generate('<B1-Motion>', x=3, y=55)
        c.event_generate('<ButtonRelease-1>', x=3, y=55)
        self.app.update()
        self.assertGreater(c.yview()[0], 0)
        old = c.yview()
        entry = self.app.basic_entries[0]
        entry.event_generate('<ButtonPress-1>', x=1, y=10)
        entry.event_generate('<B1-Motion>', x=68, y=2)
        entry.event_generate('<ButtonRelease-1>', x=68, y=2)
        self.app.update()
        self.assertEqual(c.yview(), old)

    def test_two_axis_pan_callback_and_native_registration(self):
        import ctypes as ct
        from windows_touch import GestureInfo, WM_GESTURE, GF_BEGIN, GF_END, GID_PAN
        self.select_page(2)
        table = self.app.student_table
        table.column('name', width=1500, stretch=False)
        self.app.update()
        native = self.app.page_scroll.touch
        self.assertIsNotNone(native)
        hwnd = table.winfo_id()
        self.assertIs(native.widgets.get(hwnd), table)
        def read(handle, dest):
            info = ct.cast(dest, ct.POINTER(GestureInfo)).contents
            info.id = GID_PAN
            info.x, info.y, info.flags = sequence[handle]
            return True
        sequence = [(300, 400, GF_BEGIN), (240, 320, 0), (160, 240, GF_END)]
        with patch.object(native, '_read', side_effect=read), patch.object(native, '_close') as close:
            for handle in range(3):
                self.assertEqual(native._window_proc(hwnd, WM_GESTURE, 0, handle, 1, 0), 0)
            time.sleep(.03)
            self.app.update()
            self.assertEqual(close.call_count, 3)
        self.assertGreater(table.xview()[0], 0)
        self.assertGreater(table.yview()[0], 0)
        self.assertIsNone(self.app.page_scroll._pan)
        self.app.configure_student_table()
        self.app.update()
        self.assertNotIn(table, native.widgets.values())

    def test_feedback_scroll_stays_in_dialog(self):
        canvas = self.page_canvas(4)
        before = canvas.yview()
        self.app.open_feedback()
        w = self.app.feedback_problem
        w.insert('1.0', '\n'.join(['模拟文本'] * 40))
        self.app.update()
        w.yview_moveto(0)
        w.event_generate('<MouseWheel>', delta=-120, x=8, y=8)
        self.app.update()
        self.assertGreater(w.yview()[0], 0)
        self.assertEqual(canvas.yview(), before)


    def test_statistics_sidebar_can_reach_export_on_short_window(self):
        self.select_page(3)
        side = self.app.statistics_options
        self.assertLess(side.yview()[1], 1)
        pdf_before = self.app.statistics_canvas.yview()
        self.wheel(side)
        self.assertGreater(side.yview()[0], 0)
        self.assertEqual(pdf_before, self.app.statistics_canvas.yview())
        side.yview_moveto(1)
        self.app.update()
        self.visible_point(self.app.statistics_excel)

    def test_native_windows_wheel_and_one_unit_precision(self):
        import ctypes as ct
        from ctypes import wintypes as wt
        page = self.page_canvas(1)
        widget = self.app.question_type_table
        x, y = self.visible_point(widget)
        send = ct.windll.user32.SendMessageW
        send.argtypes = [wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM]
        send.restype = ct.c_ssize_t
        widget.focus_force()
        self.app.update()
        send(widget.winfo_id(), 0x020a, ((-120 & 0xffff) << 16), y << 16 | (x & 0xffff))
        self.app.update()
        self.assertGreater(page.yview()[0],0)
        page.yview_moveto(0)
        self.app.update()
        for _ in range(8):
            self.wheel(widget,delta=-1)
        self.assertGreater(page.yview()[0],0)
        self.assertLessEqual(page.canvasy(0),6)

    @unittest.skipUnless(os.environ.get('GITHUB_ACTIONS') == 'true' and
                         os.environ.get('CI_TEST_APP_GESTURE') == '1',
                         'OS injection limited to the disposable Windows CI desktop')
    def test_windows_system_single_finger_on_pdf(self):
        """Exercise Windows gesture recognition if this CI session has an input desktop."""
        import ctypes as ct
        from ctypes import wintypes as wt
        import time

        class Pointer(ct.Structure):
            _fields_ = [('type',wt.UINT), ('id',wt.UINT), ('frame',wt.UINT), ('flags',wt.UINT),
                        ('source',wt.HANDLE), ('target',wt.HWND), ('point',wt.POINT),
                        ('other_points',wt.POINT*3), ('time',wt.DWORD), ('history',wt.UINT),
                        ('input',ct.c_int), ('keys',wt.DWORD), ('counter',ct.c_uint64),
                        ('change',ct.c_int)]

        class Contact(ct.Structure):
            _fields_ = [('pointer',Pointer), ('flags',wt.UINT), ('mask',wt.UINT),
                        ('area',wt.RECT), ('raw',wt.RECT), ('angle',wt.UINT), ('pressure',wt.UINT)]

        self.select_page(3)
        app = self.app
        app.lift()
        app.update()
        canvas = app.statistics_canvas
        app.render_statistics_page()
        app.update()
        x, y = self.visible_point(canvas)
        user = ct.WinDLL('user32', use_last_error=True)
        user.WindowFromPoint.argtypes = [wt.POINT]
        user.WindowFromPoint.restype = wt.HWND
        user.InjectTouchInput.argtypes = [wt.UINT,ct.POINTER(Contact)]
        if not all(user.WindowFromPoint(wt.POINT(x, y-i)) == canvas.winfo_id()
                   for i in range(0,121,10)):
            self.skipTest('No unobscured CI desktop for touch injection')
        self.assertEqual(ct.sizeof(Contact),144)
        # Touch injection is synchronous on some Windows builds. Deliver
        # from a worker, as hardware would, while the UI thread drains Win32
        # messages continuously. No Tk calls are made by the worker.
        from concurrent.futures import ThreadPoolExecutor
        class Synthetic(ct.Structure):
            _fields_ = [('type',wt.UINT),('touch',Contact)]
        if hasattr(user,'CreateSyntheticPointerDevice'):
            user.CreateSyntheticPointerDevice.argtypes = [wt.UINT,wt.UINT,wt.UINT]
            user.CreateSyntheticPointerDevice.restype = wt.HANDLE
            user.DestroySyntheticPointerDevice.argtypes = [wt.HANDLE]
            user.InjectSyntheticPointerInput.argtypes = [wt.HANDLE,ct.POINTER(Synthetic),wt.UINT]
        def swipe():
            contact = Contact()
            contact.pointer.type = 2
            contact.pointer.id = 0
            contact.mask = 7
            contact.angle = 90
            contact.pressure = 512
            synthetic = None
            def inject(height, flags):
                time.sleep(.02)
                contact.pointer.flags = flags
                contact.pointer.point = wt.POINT(x,height)
                contact.area = wt.RECT(x-3,height-3,x+3,height+3)
                if synthetic:
                    sample = Synthetic(2,contact)
                    return user.InjectSyntheticPointerInput(synthetic,ct.byref(sample),1)
                return user.InjectTouchInput(1,ct.byref(contact))
            try:
                if not user.InitializeTouchInjection(10,3) or not inject(y,0x10006):
                    first_error = ct.get_last_error()
                    if not hasattr(user,'CreateSyntheticPointerDevice'):
                        raise unittest.SkipTest(f'OS touch unavailable ({first_error})')
                    synthetic = user.CreateSyntheticPointerDevice(2,10,3)
                    if not synthetic or not inject(y,0x10006):
                        raise unittest.SkipTest(f'OS touch unavailable ({first_error}, {ct.get_last_error()})')
                api = 'InjectSyntheticPointerInput' if synthetic else 'InjectTouchInput'
                current = y
                try:
                    for i in range(1,13):
                        if not inject(y-10*i,0x20006):
                            raise AssertionError(f'{api} update {i}, Windows error {ct.get_last_error()}')
                        current = y-10*i
                finally:
                    inject(current,0x40000)
                return api
            finally:
                if synthetic:
                    user.DestroySyntheticPointerDevice(synthetic)
        before = canvas.yview()[0]
        with ThreadPoolExecutor(max_workers=1) as pool:
            work = pool.submit(swipe)
            while not work.done():
                app.update()
                time.sleep(.002)
            api = work.result()
        for _ in range(12):
            time.sleep(.015)
            app.update()
        self.assertGreater(canvas.yview()[0], before, api)
        print(f'Windows {api}: document scrolled after one-finger swipe',flush=True)


if __name__ == '__main__':
    unittest.main()
