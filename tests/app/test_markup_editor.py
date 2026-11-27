import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app'))

from macshot.markup.editor import Editor  # noqa: E402
from macshot.markup.model import (HighlighterShape, LineShape, OvalShape, Rect,  # noqa: E402
                                  RectShape, TextShape, highlighter_width)

TOL = 5


def draw(ed, tool, a, b, shift=False):
    ed.set_tool(tool)
    ed.press(*a, TOL, shift)
    ed.motion(*b, shift)
    ed.release(*b, shift)
    return ed.selected_shape


class DrawingTest(unittest.TestCase):
    def setUp(self):
        self.ed = Editor(400, 300)

    def test_draw_each_shape_kind(self):
        ed = self.ed
        self.assertIsInstance(draw(ed, 'rect', (10, 10), (60, 50)), RectShape)
        self.assertIsInstance(draw(ed, 'oval', (100, 10), (160, 50)), OvalShape)
        line = draw(ed, 'line', (10, 100), (100, 120))
        self.assertIsInstance(line, LineShape)
        self.assertFalse(line.arrow)
        arrow = draw(ed, 'arrow', (10, 200), (100, 250))
        self.assertTrue(arrow.arrow)
        ed.set_tool('highlighter')
        ed.press(200, 200, TOL)
        for x in range(201, 260, 3):
            ed.motion(x, 200)
        ed.release(260, 200)
        hl = ed.selected_shape
        self.assertIsInstance(hl, HighlighterShape)
        self.assertGreater(len(hl.points), 10)
        self.assertEqual(hl.width, highlighter_width(ed.line_width))
        self.assertEqual(len(ed.doc.shapes), 5)
        self.assertEqual(len(ed.history.undo_stack), 5)

    def test_shapes_use_current_style(self):
        ed = self.ed
        ed.set_stroke((0, 0, 1, 1))
        ed.set_fill((0, 1, 0, 1))
        ed.set_line_width(9)
        r = draw(ed, 'rect', (10, 10), (60, 50))
        self.assertEqual((r.stroke, r.fill, r.width), ((0, 0, 1, 1), (0, 1, 0, 1), 9))

    def test_shift_constrains_while_drawing(self):
        ed = self.ed
        r = draw(ed, 'rect', (10, 10), (60, 30), shift=True)
        self.assertEqual(r.bounds(), (10, 10, 60, 60))
        o = draw(ed, 'oval', (200, 200), (180, 150), shift=True)
        x0, y0, x1, y1 = o.bounds()
        self.assertEqual(x1 - x0, y1 - y0)
        ln = draw(ed, 'line', (300, 10), (380, 18), shift=True)
        self.assertEqual((ln.x2, ln.y2), (380, 10))

    def test_shift_pressed_mid_drag(self):
        ed = self.ed
        ed.set_tool('rect')
        ed.press(10, 10, TOL)
        ed.motion(60, 30)
        ed.reapply_modifiers(True)
        self.assertEqual(ed.selected_shape.bounds(), (10, 10, 60, 60))
        ed.reapply_modifiers(False)
        self.assertEqual(ed.selected_shape.bounds(), (10, 10, 60, 30))
        ed.release(60, 30)

    def test_click_without_drag_creates_nothing(self):
        ed = self.ed
        ed.set_tool('rect')
        ed.press(10, 10, TOL)
        ed.release(10.5, 10.5)
        self.assertEqual(ed.doc.shapes, [])
        self.assertFalse(ed.history.can_undo)
        self.assertIsNone(ed.selected)

    def test_select_mode_click_empty_deselects(self):
        ed = self.ed
        draw(ed, 'rect', (10, 10), (60, 50))
        ed.set_tool('select')
        ed.press(200, 200, TOL)
        ed.release(200, 200)
        self.assertIsNone(ed.selected)
        self.assertEqual(len(ed.doc.shapes), 1)


class EditingTest(unittest.TestCase):
    def setUp(self):
        self.ed = Editor(400, 300)
        draw(self.ed, 'rect', (10, 10), (60, 50))
        self.ed.set_tool('select')
        self.ed.deselect()

    def test_select_and_move(self):
        ed = self.ed
        ed.press(10, 30, TOL)      # on the border
        self.assertEqual(ed.selected, 0)
        ed.motion(30, 40)
        ed.release(30, 40)
        self.assertEqual(ed.doc.shapes[0].bounds(), (30, 20, 80, 60))
        ed.undo()
        self.assertEqual(ed.doc.shapes[0].bounds(), (10, 10, 60, 50))

    def test_move_with_shift_locks_axis(self):
        ed = self.ed
        ed.press(10, 30, TOL)
        ed.motion(40, 35, shift=True)
        ed.release(40, 35, shift=True)
        self.assertEqual(ed.doc.shapes[0].bounds(), (40, 10, 90, 50))

    def test_resize_handle(self):
        ed = self.ed
        ed.press(10, 30, TOL)
        ed.release(10, 30)
        ed.press(60, 50, TOL)       # se handle
        ed.motion(100, 90)
        ed.release(100, 90)
        self.assertEqual(ed.doc.shapes[0].bounds(), (10, 10, 100, 90))

    def test_line_midpoint_handle_curves(self):
        ed = self.ed
        ln = draw(ed, 'arrow', (100, 200), (300, 200))
        ed.press(200, 200, TOL)    # green midpoint handle
        ed.motion(200, 150)
        ed.release(200, 150)
        self.assertEqual(ln.mid, (200, 150))
        ed.undo()
        self.assertIsNone(ed.doc.shapes[-1].mid)

    def test_delete_selected_and_undo(self):
        ed = self.ed
        ed.press(10, 30, TOL)
        ed.release(10, 30)
        self.assertTrue(ed.delete_selected())
        self.assertEqual(ed.doc.shapes, [])
        self.assertFalse(ed.delete_selected())
        ed.undo()
        self.assertEqual(len(ed.doc.shapes), 1)
        ed.redo()
        self.assertEqual(ed.doc.shapes, [])

    def test_recolour_selected_and_coalesce(self):
        ed = self.ed
        ed.press(10, 30, TOL)
        ed.release(10, 30)
        n = len(ed.history.undo_stack)
        ed.set_stroke((0, 0, 0, 1))
        self.assertEqual(ed.doc.shapes[0].stroke, (0, 0, 0, 1))
        for w in (5, 6, 7, 8):
            ed.set_line_width(w)
        self.assertEqual(ed.doc.shapes[0].width, 8)
        self.assertEqual(len(ed.history.undo_stack), n + 2)   # colour + width
        ed.undo()
        self.assertEqual(ed.doc.shapes[0].width, 4)
        ed.undo()
        self.assertEqual(ed.doc.shapes[0].stroke, (0.93, 0.16, 0.16, 1.0))

    def test_fill_only_on_fillable(self):
        ed = self.ed
        ln = draw(ed, 'line', (100, 200), (300, 200))
        ed.set_fill((1, 0, 0, 1))
        self.assertFalse(hasattr(ln, 'fill') and ln.fill)

    def test_escape_sequence(self):
        ed = self.ed
        ed.set_tool('rect')
        draw(ed, 'rect', (100, 100), (150, 150))
        self.assertEqual(ed.escape(), 'deselected')
        self.assertEqual(ed.escape(), 'tool-reset')
        self.assertEqual(ed.tool, 'select')
        self.assertIsNone(ed.escape())

    def test_cursor(self):
        ed = self.ed
        self.assertEqual(ed.cursor_at(10, 30, TOL), 'move')
        ed.set_tool('rect')
        self.assertEqual(ed.cursor_at(200, 200, TOL), 'crosshair')
        ed.begin_crop()
        self.assertEqual(ed.cursor_at(0, 0, TOL), 'nw-resize')
        self.assertEqual(ed.cursor_at(200, 150, TOL), 'move')


class TextTest(unittest.TestCase):
    def test_new_text_commit_and_undo(self):
        ed = Editor(400, 300)
        ed.set_tool('text')
        res = ed.press(50, 50, TOL)
        self.assertEqual(res[0], 'edit-text')
        self.assertTrue(ed.editing_text)
        ed.finish_text('Hello')
        self.assertEqual(ed.doc.shapes[0].text, 'Hello')
        self.assertTrue(ed.history.can_undo)
        ed.undo()
        self.assertEqual(ed.doc.shapes, [])

    def test_empty_text_is_removed_without_undo_entry(self):
        ed = Editor(400, 300)
        ed.set_tool('text')
        ed.press(50, 50, TOL)
        ed.finish_text('   ')
        self.assertEqual(ed.doc.shapes, [])
        self.assertFalse(ed.history.can_undo)

    def test_double_click_edits_existing_text(self):
        ed = Editor(400, 300)
        ed.set_tool('text')
        ed.press(50, 50, TOL)
        ed.finish_text('Hi')
        res = ed.double_click(55, 55, TOL)
        self.assertEqual(res, ('edit-text', 0))
        ed.begin_text_edit(0)
        ed.finish_text('Hi there')
        self.assertEqual(ed.doc.shapes[0].text, 'Hi there')
        ed.undo()
        self.assertEqual(ed.doc.shapes[0].text, 'Hi')

    def test_text_size_applies_to_selected_text(self):
        ed = Editor(400, 300)
        ed.set_tool('text')
        ed.press(50, 50, TOL)
        ed.finish_text('Hi')
        ed.set_text_size(48)
        self.assertEqual(ed.doc.shapes[0].size, 48)
        self.assertIsInstance(ed.doc.shapes[0], TextShape)


class CropFlowTest(unittest.TestCase):
    def setUp(self):
        self.ed = Editor(400, 300)

    def crop_drag(self, handle_pt, to, shift=False, snap=0.0):
        self.ed.press(*handle_pt, TOL)
        self.ed.motion(*to, shift, snap)
        self.ed.release(*to, shift, snap)

    def test_apply_with_enter_and_undo_restores(self):
        ed = self.ed
        draw(ed, 'rect', (300, 200), (390, 290))   # will fall outside the crop
        ed.begin_crop()
        self.assertEqual(ed.view_rect().as_tuple(), (0, 0, 400, 300))
        self.crop_drag((400, 300), (200, 150))
        self.assertEqual(ed.crop.rect.as_tuple(), (0, 0, 200, 150))
        self.assertEqual(ed.enter(), 'crop-applied')
        self.assertFalse(ed.cropping)
        self.assertEqual(ed.doc.output_rect.as_tuple(), (0, 0, 200, 150))
        self.assertEqual(ed.view_rect().as_tuple(), (0, 0, 200, 150))
        # annotation outside the crop is kept, and comes back on undo
        self.assertEqual(len(ed.doc.shapes), 1)
        ed.undo()
        self.assertIsNone(ed.doc.crop)
        self.assertEqual(ed.doc.shapes[0].bounds(), (300, 200, 390, 290))

    def test_toggle_crop_applies(self):
        ed = self.ed
        ed.toggle_crop()
        self.crop_drag((0, 0), (10, 20))
        ed.toggle_crop()
        self.assertEqual(ed.doc.crop.as_tuple(), (10, 20, 390, 280))

    def test_escape_cancels_crop_only(self):
        ed = self.ed
        draw(ed, 'rect', (10, 10), (60, 50))
        ed.begin_crop()
        self.crop_drag((0, 0), (100, 100))
        self.assertEqual(ed.escape(), 'crop-cancelled')
        self.assertIsNone(ed.doc.crop)
        self.assertEqual(len(ed.doc.shapes), 1)
        self.assertEqual(len(ed.history.undo_stack), 1)

    def test_recrop_starts_from_current_crop(self):
        ed = self.ed
        ed.begin_crop()
        self.crop_drag((0, 0), (100, 100))
        ed.apply_crop()
        ed.begin_crop()
        self.assertEqual(ed.crop.rect.as_tuple(), (100, 100, 300, 200))
        # widen again: the full image is still there (non-destructive)
        self.crop_drag((100, 100), (0, 0))
        ed.apply_crop()
        self.assertIsNone(ed.doc.crop)

    def test_shift_keeps_aspect_and_snap(self):
        ed = self.ed
        ed.begin_crop()
        self.crop_drag((400, 300), (200, 100), shift=True)
        r = ed.crop.rect
        self.assertAlmostEqual(r.w / r.h, 4 / 3, delta=0.02)
        self.crop_drag((r.right, r.bottom), (396, 297), snap=6)
        self.assertEqual((ed.crop.rect.right, ed.crop.rect.bottom), (400, 300))

    def test_crop_rotated_image(self):
        ed = self.ed
        ed.rotate(True)
        self.assertEqual(ed.doc.size, (300, 400))
        ed.begin_crop()
        self.assertEqual(ed.crop.rect.as_tuple(), (0, 0, 300, 400))
        self.crop_drag((300, 400), (150, 380))
        ed.apply_crop()
        self.assertEqual(ed.doc.crop.as_tuple(), (0, 0, 150, 380))
        # rotating back maps the crop into the original frame
        ed.rotate(False)
        self.assertEqual(ed.doc.crop.as_tuple(), (0, 150, 380, 150))

    def test_rotate_while_cropping(self):
        ed = self.ed
        ed.begin_crop()
        self.crop_drag((0, 0), (10, 20))
        ed.rotate(True)
        self.assertTrue(ed.cropping)
        self.assertEqual((ed.crop.W, ed.crop.H), (300, 400))
        self.assertEqual(ed.crop.rect.as_tuple(), (0, 10, 280, 390))

    def test_undo_while_cropping_cancels_session(self):
        ed = self.ed
        draw(ed, 'rect', (10, 10), (60, 50))
        ed.begin_crop()
        self.assertTrue(ed.undo())
        self.assertFalse(ed.cropping)
        self.assertEqual(len(ed.doc.shapes), 1)

    def test_double_click_inside_applies(self):
        ed = self.ed
        ed.begin_crop()
        self.crop_drag((0, 0), (50, 50))
        ed.press(200, 200, TOL)      # starts a move as part of the double click
        self.assertEqual(ed.double_click(200, 200, TOL), 'crop-applied')
        ed.motion(210, 210)          # late events of the gesture are harmless
        ed.release(210, 210)
        self.assertEqual(ed.doc.crop.as_tuple(), (50, 50, 350, 250))

    def test_switching_tool_cancels_crop(self):
        ed = self.ed
        ed.begin_crop()
        self.crop_drag((0, 0), (50, 50))
        ed.set_tool('arrow')
        self.assertFalse(ed.cropping)
        self.assertIsNone(ed.doc.crop)

    def test_shapes_not_editable_while_cropping(self):
        ed = self.ed
        draw(ed, 'rect', (10, 10), (60, 50))
        ed.begin_crop()
        ed.press(10, 30, TOL)    # on the rect border, but inside the crop: move crop
        ed.motion(20, 30)
        ed.release(20, 30)
        self.assertEqual(ed.doc.shapes[0].bounds(), (10, 10, 60, 50))


class CropDoubleClickTest(unittest.TestCase):
    def test_release_after_double_click_apply(self):
        ed = Editor(100, 80)
        ed.begin_crop()
        ed.press(50, 40, TOL)                     # inside the frame: move drag
        self.assertEqual(ed.double_click(50, 40, TOL), 'crop-applied')
        ed.motion(52, 41)
        ed.release(53, 41)                        # must not raise
        self.assertFalse(ed.cropping)
        self.assertFalse(ed.dragging)


class RevertRotateTest(unittest.TestCase):
    def test_revert_is_undoable(self):
        ed = Editor(400, 300)
        draw(ed, 'rect', (10, 10), (60, 50))
        ed.rotate(True)
        ed.begin_crop()
        ed.press(0, 0, TOL)
        ed.release(10, 10)
        ed.apply_crop()
        self.assertTrue(ed.dirty)
        ed.revert()
        self.assertFalse(ed.dirty)
        self.assertEqual(ed.doc.shapes, [])
        self.assertEqual(ed.doc.rotation, 0)
        ed.undo()
        self.assertTrue(ed.dirty)
        self.assertEqual(ed.doc.rotation, 1)

    def test_four_rotations_restore_shapes(self):
        ed = Editor(400, 300)
        r = draw(ed, 'rect', (10, 10), (60, 50))
        b = r.bounds()
        for _ in range(4):
            ed.rotate(True)
        self.assertEqual(ed.doc.shapes[0].bounds(), b)
        self.assertEqual(len(ed.history.undo_stack), 5)

    def test_prepare_done_applies_pending_crop(self):
        ed = Editor(400, 300)
        ed.begin_crop()
        ed.press(0, 0, TOL)
        ed.release(30, 40)
        ed.prepare_done()
        self.assertEqual(ed.doc.output_rect.as_tuple(), (30, 40, 370, 260))

    def test_hits_outside_view_ignored(self):
        ed = Editor(400, 300)
        draw(ed, 'rect', (300, 200), (390, 290))
        ed.doc.set_crop(Rect(0, 0, 100, 100))
        ed.set_tool('select')
        ed.deselect()
        ed.press(300, 250, TOL)
        self.assertIsNone(ed.selected)


if __name__ == '__main__':
    unittest.main()
