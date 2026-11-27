"""Markup v2 editor operations and rendering."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app'))

from macshot.markup.editor import Editor  # noqa: E402
from macshot.markup.model import (BubbleShape, FreehandShape, LineShape,  # noqa: E402
                                  LoupeShape, OvalShape, PolygonShape, RectShape,
                                  RoundRectShape, SpotlightShape, StarShape, TextShape)

try:
    import cairo
    from macshot.markup import render
    HAVE_CAIRO = True
except Exception:  # noqa: BLE001
    HAVE_CAIRO = False

TOL = 5


def draw(ed, tool, a, b, shift=False, via=()):
    ed.set_tool(tool)
    ed.press(*a, TOL, shift)
    for p in via:
        ed.motion(*p, shift)
    ed.motion(*b, shift)
    ed.release(*b, shift)
    return ed.selected_shape


def rect_stroke(x0, y0, x1, y1, step=4):
    pts = []
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0 + 6)]
    for (ax, ay), (bx, by) in zip(corners, corners[1:]):
        n = max(1, int(math.hypot(bx - ax, by - ay) / step))
        pts += [(ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(n)]
    return pts + [corners[-1]]


class NewToolsTest(unittest.TestCase):
    def setUp(self):
        self.ed = Editor(600, 400)

    def test_box_tools_create_their_shapes(self):
        ed = self.ed
        for i, (tool, cls) in enumerate((('roundrect', RoundRectShape), ('bubble', BubbleShape),
                                         ('star', StarShape), ('polygon', PolygonShape),
                                         ('spotlight', SpotlightShape))):
            x = 10 + i * 115
            s = draw(ed, tool, (x, 10), (x + 100, 90))
            self.assertIsInstance(s, cls, tool)
            self.assertEqual(s.bounds(), (x, 10, x + 100, 90))
        self.assertEqual(len(ed.history.undo_stack), 5)

    def test_shift_constrains_new_box_shapes(self):
        s = draw(self.ed, 'star', (10, 10), (110, 50), shift=True)
        self.assertEqual(s.bounds(), (10, 10, 110, 110))

    def test_loupe_drag_sets_radius(self):
        s = draw(self.ed, 'loupe', (200, 200), (260, 280))
        self.assertIsInstance(s, LoupeShape)
        self.assertEqual((s.cx, s.cy, s.r), (200, 200, 100))
        self.assertEqual(s.mag, 2.0)

    def test_loupe_click_creates_nothing(self):
        ed = self.ed
        draw(ed, 'loupe', (200, 200), (201, 201))
        self.assertEqual(ed.doc.shapes, [])

    def test_fill_only_on_closed_shapes(self):
        ed = self.ed
        ed.set_fill((0, 1, 0, 1))
        self.assertEqual(draw(ed, 'star', (10, 10), (110, 90)).fill, (0, 1, 0, 1))
        self.assertFalse(hasattr(draw(ed, 'loupe', (300, 300), (340, 300)), 'fill'))
        self.assertIsNone(draw(ed, 'spotlight', (10, 200), (110, 290)).fill)

    def test_draw_tool_with_pressure(self):
        ed = self.ed
        ed.set_tool('draw')
        ed.press(10, 10, TOL, pressure=0.2)
        ed.motion(20, 10, pressure=0.5)
        ed.motion(30, 12, pressure=0.9)
        ed.release(30, 12)
        s = ed.selected_shape
        self.assertIsInstance(s, FreehandShape)
        self.assertEqual(s.pressures, [0.2, 0.5, 0.9])

    def test_draw_tool_never_recognises(self):
        ed = self.ed
        pts = rect_stroke(50, 50, 250, 180)
        s = draw(ed, 'draw', pts[0], pts[-1], via=pts[1:-1])
        self.assertIsInstance(s, FreehandShape)
        self.assertIsNone(s.pressures)
        self.assertIsNone(ed.sketch_choice)


class SketchTest(unittest.TestCase):
    def setUp(self):
        self.ed = Editor(600, 400)

    def sketch_rect(self):
        pts = rect_stroke(50, 50, 250, 180)
        return draw(self.ed, 'sketch', pts[0], pts[-1], via=pts[1:-1])

    def test_rough_rectangle_becomes_rectangle(self):
        s = self.sketch_rect()
        self.assertIsInstance(s, RectShape)
        x0, y0, x1, y1 = s.bounds()
        self.assertLess(abs(x0 - 50) + abs(y0 - 50) + abs(x1 - 250) + abs(y1 - 180), 8)
        self.assertEqual(self.ed.sketch_choice['kind'], 'rect')
        self.assertEqual(len(self.ed.history.undo_stack), 1)

    def test_use_original_is_undoable(self):
        ed = self.ed
        self.sketch_rect()
        self.assertTrue(ed.use_sketch_original())
        self.assertIsInstance(ed.doc.shapes[0], FreehandShape)
        self.assertIsNone(ed.sketch_choice)
        ed.undo()
        self.assertIsInstance(ed.doc.shapes[0], RectShape)
        ed.undo()
        self.assertEqual(ed.doc.shapes, [])
        ed.redo()
        ed.redo()
        self.assertIsInstance(ed.doc.shapes[0], FreehandShape)

    def test_choice_cleared_by_next_press(self):
        ed = self.ed
        self.sketch_rect()
        ed.press(500, 350, TOL)
        ed.release(500, 350)
        self.assertIsNone(ed.sketch_choice)
        self.assertFalse(ed.use_sketch_original())

    def test_recognised_counts_are_clamped(self):
        like = FreehandShape(points=[(0, 0), (1, 1)])
        star = self.ed._shape_from_recognition(('star', (0, 0, 100, 100), 20), like)
        self.assertEqual(star.points, 12)
        poly = self.ed._shape_from_recognition(('polygon', (0, 0, 100, 100), 2), like)
        self.assertEqual(poly.sides, 3)

    def test_unrecognised_sketch_stays_freehand(self):
        s = draw(self.ed, 'sketch', (10, 10), (100, 30), via=[(30, 60), (50, 0), (70, 70)])
        self.assertIsInstance(s, FreehandShape)
        self.assertIsNone(self.ed.sketch_choice)

    def test_sketch_line_and_style(self):
        ed = self.ed
        ed.set_stroke((0, 0, 1, 1))
        ed.set_line_width(7)
        s = draw(ed, 'sketch', (10, 10), (200, 100), via=[(100, 55)])
        self.assertIsInstance(s, LineShape)
        self.assertEqual((s.stroke, s.width, s.arrow), ((0, 0, 1, 1), 7, False))


class EditOpsTest(unittest.TestCase):
    def setUp(self):
        self.ed = Editor(600, 400)
        self.r = draw(self.ed, 'rect', (100, 100), (200, 160))

    def test_alt_drag_duplicates(self):
        ed = self.ed
        ed.set_tool('select')
        ed.press(120, 100, TOL, alt=True)
        ed.motion(170, 100)
        ed.release(170, 100)
        self.assertEqual(len(ed.doc.shapes), 2)
        self.assertEqual(ed.doc.shapes[0].bounds(), (100, 100, 200, 160))
        self.assertEqual(ed.doc.shapes[1].bounds(), (150, 100, 250, 160))
        self.assertEqual(ed.selected, 1)
        ed.undo()
        self.assertEqual(len(ed.doc.shapes), 1)

    def test_alt_drag_with_shift_constrains_axis(self):
        ed = self.ed
        ed.press(120, 100, TOL, alt=True)
        ed.motion(170, 110, shift=True)
        ed.release(170, 110, shift=True)
        self.assertEqual(ed.doc.shapes[1].bounds(), (150, 100, 250, 160))

    def test_nudge_coalesces_into_one_undo(self):
        ed = self.ed
        n = len(ed.history.undo_stack)
        ed.nudge(1, 0)
        ed.nudge(1, 0)
        ed.nudge(0, 10)
        self.assertEqual(ed.selected_shape.bounds(), (102, 110, 202, 170))
        self.assertEqual(len(ed.history.undo_stack), n + 1)
        ed.undo()
        self.assertEqual(ed.doc.shapes[0].bounds(), (100, 100, 200, 160))

    def test_nudge_without_selection(self):
        ed = self.ed
        ed.deselect()
        self.assertFalse(ed.nudge(1, 0))

    def test_delete(self):
        ed = self.ed
        self.assertTrue(ed.delete_selected())
        self.assertEqual(ed.doc.shapes, [])

    def test_style_dash_shadow_undoable(self):
        ed = self.ed
        ed.set_dash(True)
        ed.set_shadow(True)
        self.assertTrue(self.ed.selected_shape.dash)
        self.assertTrue(self.ed.selected_shape.shadow)
        ed.undo()
        self.assertFalse(ed.doc.shapes[0].shadow)
        self.assertTrue(ed.doc.shapes[0].dash)
        # new shapes take the current style
        s = draw(ed, 'oval', (300, 300), (350, 350))
        self.assertTrue(s.dash and s.shadow)

    def test_arrowheads(self):
        ed = self.ed
        a = draw(ed, 'arrow', (10, 300), (200, 300))
        self.assertEqual((a.arrow_start, a.arrow), (False, True))
        ed.set_arrowheads(True, True)
        self.assertEqual((a.arrow_start, a.arrow), (True, True))
        ed.set_arrowheads(False, False)
        self.assertEqual(a.kind, 'line')
        ed.undo()
        self.assertEqual(ed.doc.shapes[-1].kind, 'arrow')
        b = draw(ed, 'arrow', (10, 350), (200, 350))
        self.assertTrue(b.arrow)             # an Arrow tool shape always has a head
        ed.set_arrowheads(True, False)
        c = draw(ed, 'arrow', (10, 380), (200, 380))
        self.assertEqual((c.arrow_start, c.arrow), (True, False))
        line = draw(ed, 'line', (300, 10), (400, 10))
        self.assertEqual((line.arrow_start, line.arrow), (False, False))

    def test_handles_of_new_shapes_are_draggable(self):
        ed = self.ed
        s = draw(ed, 'star', (300, 50), (500, 150))
        hx, hy = dict(s.handles())['points']
        ed.press(hx, hy, TOL)
        ed.motion(500, hy)
        ed.release(500, hy)
        self.assertEqual(s.points, 12)
        ed.undo()
        self.assertEqual(ed.doc.shapes[-1].points, 5)


class TextStyleTest(unittest.TestCase):
    def test_text_style_applies_and_is_default(self):
        ed = Editor(600, 400)
        ed.set_tool('text')
        ed.press(10, 10, TOL)
        ed.finish_text('Hi')
        t = ed.doc.shapes[0]
        ed.selected = 0
        ed.set_text_font('Serif', 40)
        ed.set_text_flag('italic', True)
        ed.set_text_flag('underline', True)
        ed.set_text_flag('bold', False)
        ed.set_text_align('center')
        self.assertEqual((t.font, t.size, t.italic, t.underline, t.bold, t.align),
                         ('Serif', 40, True, True, False, 'center'))
        ed.deselect()
        ed.set_tool('text')
        ed.press(10, 200, TOL)
        ed.finish_text('Again')
        t2 = ed.doc.shapes[1]
        self.assertEqual((t2.font, t2.italic, t2.align), ('Serif', True, 'center'))
        for _ in range(6):
            ed.undo()
        self.assertEqual((ed.doc.shapes[0].font, ed.doc.shapes[0].italic), ('Sans', False))
        with self.assertRaises(ValueError):
            ed.set_text_align('justify')

    def test_text_box_resize_via_handle(self):
        ed = Editor(600, 400)
        ed.set_tool('text')
        ed.press(10, 10, TOL)
        ed.finish_text('hello wide world')
        ed.selected = 0
        t = ed.doc.shapes[0]
        hx, hy = t.handles()[0][1]
        ed.press(hx, hy, TOL)
        ed.release(100, hy)
        self.assertGreater(t.box_w, 0)
        ed.undo()
        self.assertEqual(ed.doc.shapes[0].box_w, 0)


def px(surf, x, y):
    surf.flush()
    o = y * surf.get_stride() + x * 4
    b, g, r, a = surf.get_data()[o:o + 4]
    return (r, g, b, a)


def white(w, h):
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    c = cairo.Context(s)
    c.set_source_rgb(1, 1, 1)
    c.paint()
    return s


@unittest.skipUnless(HAVE_CAIRO, 'pycairo not available')
class RenderV2Test(unittest.TestCase):
    def render(self, ed, img):
        return render.render_output(ed.doc, img)

    def test_new_shapes_render_outline(self):
        ed = Editor(400, 300)
        img = white(400, 300)
        draw(ed, 'roundrect', (10, 10), (110, 90))
        draw(ed, 'star', (200, 10), (300, 110))
        draw(ed, 'polygon', (10, 150), (110, 250))
        draw(ed, 'bubble', (200, 150), (300, 220))
        out = self.render(ed, img)
        red = lambda p: p[0] > 200 and p[1] < 80   # noqa: E731
        self.assertTrue(red(px(out, 60, 10)))          # roundrect top edge
        self.assertEqual(px(out, 11, 11), (255, 255, 255, 255))   # rounded corner
        self.assertTrue(red(px(out, 250, 11)))         # star top point
        self.assertEqual(px(out, 250, 60), (255, 255, 255, 255))  # star centre
        self.assertTrue(red(px(out, 60, 151)))         # polygon top vertex
        tx, ty = ed.doc.shapes[3].tail_point()
        self.assertTrue(red(px(out, int(tx), int(ty) - 3)))  # bubble tail

    def test_spotlight_dims_outside(self):
        ed = Editor(200, 100)
        draw(ed, 'spotlight', (50, 20), (150, 80))
        out = self.render(ed, white(200, 100))
        self.assertEqual(px(out, 100, 50), (255, 255, 255, 255))
        r, g, b, _a = px(out, 10, 10)
        self.assertLess(r, 130)
        self.assertGreater(r, 100)

    def test_loupe_magnifies_full_res(self):
        img = white(300, 300)
        c = cairo.Context(img)
        c.set_source_rgb(0, 0, 0)
        c.rectangle(150, 140, 1, 20)      # 1 px wide black bar at x = 150
        c.fill()
        ed = Editor(300, 300)
        ed.set_line_width(2)
        draw(ed, 'loupe', (140, 150), (140, 210))     # r = 60, mag 2
        out = self.render(ed, img)
        # x = 150 is 10 px right of the centre, shown 20 px right: 2 px wide
        self.assertLess(px(out, 160, 150)[0], 100)
        self.assertLess(px(out, 161, 150)[0], 100)
        self.assertEqual(px(out, 150, 150), (255, 255, 255, 255))
        ed.doc.shapes[0].mag = 4.0
        out = self.render(ed, img)
        self.assertLess(px(out, 181, 150)[0], 100)

    def test_loupe_shows_shapes_below(self):
        ed = Editor(300, 300)
        draw(ed, 'line', (100, 150), (200, 150))
        draw(ed, 'loupe', (130, 150), (130, 200))
        out = self.render(ed, white(300, 300))
        # line width 4 doubled: red 3 px from the centre line inside the loupe
        self.assertGreater(px(out, 130, 153)[0], 200)
        self.assertLess(px(out, 130, 153)[1], 80)
        self.assertEqual(px(out, 130, 156), (255, 255, 255, 255))

    def test_dash_and_shadow(self):
        ed = Editor(300, 200)
        ed.set_dash(True)
        draw(ed, 'line', (10, 50), (290, 50))
        out = self.render(ed, white(300, 200))
        row = [px(out, x, 50)[1] < 100 for x in range(20, 280)]
        self.assertTrue(any(row) and not all(row))
        ed2 = Editor(300, 200)
        ed2.set_shadow(True)
        draw(ed2, 'rect', (50, 50), (150, 150))
        out = self.render(ed2, white(300, 200))
        sh = px(out, 154, 100)          # right of the rect's right edge: shadow
        self.assertLess(sh[0], 250)
        self.assertEqual(sh[0], sh[1])  # grey, not red

    def test_freehand_and_pressure_render(self):
        ed = Editor(300, 200)
        ed.set_tool('draw')
        ed.press(20, 100, TOL, pressure=0.0)
        for x in range(30, 281, 10):
            ed.motion(x, 100, pressure=x / 280)
        ed.release(280, 100)
        out = self.render(ed, white(300, 200))
        thin = sum(px(out, 40, y)[1] < 100 for y in range(80, 120))
        thick = sum(px(out, 270, y)[1] < 100 for y in range(80, 120))
        self.assertGreater(thick, thin)

    def test_dashed_pressure_stroke_keeps_gaps(self):
        # a pen stroke is drawn segment by segment; the dash phase must carry
        # over, or every short segment starts a new dash and the line is solid
        ed = Editor(300, 200)
        ed.set_dash(True)
        ed.set_tool('draw')
        ed.press(10, 100, TOL, pressure=0.7)
        for x in range(12, 291, 2):
            ed.motion(x, 100, pressure=0.7)
        ed.release(290, 100)
        out = self.render(ed, white(300, 200))
        row = [px(out, x, 100)[1] < 100 for x in range(20, 280)]
        self.assertTrue(any(row) and not all(row))

    def test_text_styles_render(self):
        ed = Editor(400, 200)
        ed.set_tool('text')
        ed.press(10, 10, TOL)
        ed.finish_text('Hello')
        ed.selected = 0
        plain = self.render(ed, white(400, 200))
        ed.set_text_flag('underline', True)
        under = self.render(ed, white(400, 200))
        t = ed.doc.shapes[0]
        y = int(t.y + t.ext_h) - 2
        count = lambda s: sum(px(s, x, yy)[1] < 100 for x in range(10, 60) for yy in range(y - 6, y + 4))  # noqa: E731
        self.assertGreater(count(under), count(plain))

    def test_text_wrap_and_align(self):
        lines = render.wrap_text('aa bb cc', 50, lambda s: len(s) * 10)
        self.assertEqual(lines, ['aa bb', 'cc'])
        self.assertEqual(render.wrap_text('abcdefgh', 30, lambda s: len(s) * 10), ['abc', 'def', 'gh'])
        self.assertEqual(render.wrap_text('a\nb', 0, len), ['a', 'b'])
        ed = Editor(400, 200)
        ed.set_tool('text')
        ed.press(10, 10, TOL)
        ed.finish_text('Hi')
        t = ed.doc.shapes[0]
        t.box_w = 300
        t.align = 'right'
        out = self.render(ed, white(400, 200))
        left = sum(px(out, x, y)[1] < 100 for x in range(10, 100) for y in range(10, 40))
        right = sum(px(out, x, y)[1] < 100 for x in range(250, 315) for y in range(10, 40))
        self.assertEqual(left, 0)
        self.assertGreater(right, 20)

    def test_rotated_new_shapes_render(self):
        ed = Editor(400, 300)
        draw(ed, 'star', (10, 10), (110, 110))
        ed.rotate(True)
        out = self.render(ed, white(400, 300))
        self.assertEqual((out.get_width(), out.get_height()), (300, 400))


if __name__ == '__main__':
    unittest.main()
