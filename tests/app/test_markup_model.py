import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app'))

from macshot.markup import model as m  # noqa: E402
from macshot.markup.model import (CropSession, Document, History, HighlighterShape,  # noqa: E402
                                  LineShape, OvalShape, Rect, RectShape, TextShape)


class NoGtkTest(unittest.TestCase):
    def test_model_has_no_gi_imports(self):
        with open(m.__file__, encoding='utf-8') as f:
            src = f.read()
        self.assertNotIn('import gi', src)
        self.assertNotIn('gi.repository', src)
        from macshot.markup import editor
        with open(editor.__file__, encoding='utf-8') as f:
            src = f.read()
        self.assertNotIn('gi.repository', src)


class GeometryTest(unittest.TestCase):
    def test_dist_point_segment(self):
        self.assertAlmostEqual(m.dist_point_segment(5, 5, 0, 0, 10, 0), 5)
        self.assertAlmostEqual(m.dist_point_segment(-3, 4, 0, 0, 10, 0), 5)
        self.assertAlmostEqual(m.dist_point_segment(1, 1, 0, 0, 0, 0), math.sqrt(2))

    def test_constrain_45(self):
        self.assertEqual(m.constrain_45(0, 0, 10, 2), (10, 0))
        self.assertEqual(m.constrain_45(0, 0, 1, -10), (0, -10))
        x, y = m.constrain_45(0, 0, 10, 9)
        self.assertEqual((x, y), (10, 10))
        x, y = m.constrain_45(0, 0, -9, 10)
        self.assertEqual((x, y), (-10, 10))

    def test_constrain_square(self):
        self.assertEqual(m.constrain_square(0, 0, 10, 4), (10, 10))
        self.assertEqual(m.constrain_square(10, 10, 4, 0), (0, 0))
        self.assertEqual(m.constrain_square(0, 0, -3, 8), (-8, 8))

    def test_rotate_point_roundtrip(self):
        w, h = 200, 100
        for p in [(0, 0), (200, 100), (30, 70)]:
            q = m.rotate_point(*p, w, h, cw=True)
            back = m.rotate_point(*q, h, w, cw=False)
            self.assertEqual(back, p)
        self.assertEqual(m.rotate_point(0, 0, w, h, True), (100, 0))
        self.assertEqual(m.rotate_point(0, 0, w, h, False), (0, 200))

    def test_rotate_rect(self):
        r = m.rotate_rect(Rect(10, 20, 30, 40), 200, 100, cw=True)
        self.assertEqual(r.as_tuple(), (40, 10, 40, 30))
        back = m.rotate_rect(r, 100, 200, cw=False)
        self.assertEqual(back.as_tuple(), (10, 20, 30, 40))
        four = Rect(10, 20, 30, 40)
        w, h = 200, 100
        for _ in range(4):
            four = m.rotate_rect(four, w, h, True)
            w, h = h, w
        self.assertEqual(four.as_tuple(), (10, 20, 30, 40))


class ShapeTest(unittest.TestCase):
    def test_line_hit_and_handles(self):
        s = LineShape(width=4, x1=0, y1=0, x2=100, y2=0)
        self.assertTrue(s.hit(50, 3, 2))
        self.assertFalse(s.hit(50, 10, 2))
        names = [n for n, _ in s.handles()]
        self.assertEqual(names, ['p1', 'p2', 'mid'])
        self.assertEqual(dict(s.handles())['mid'], (50, 0))

    def test_line_midpoint_curves(self):
        s = LineShape(x1=0, y1=0, x2=100, y2=0)
        start = LineShape(**{k: getattr(s, k) for k in ('x1', 'y1', 'x2', 'y2')})
        s.drag_handle(start, 'mid', 50, 40)
        self.assertEqual(s.mid, (50, 40))
        # the curve passes through the green handle at t=0.5
        px, py = s.point_at(0.5)
        self.assertAlmostEqual(px, 50)
        self.assertAlmostEqual(py, 40)
        self.assertTrue(s.hit(50, 40, 1))
        self.assertFalse(s.hit(50, 0, 1))
        # dragging back onto the straight midpoint straightens it
        s.drag_handle(start, 'mid', 50.3, 0.2)
        self.assertIsNone(s.mid)

    def test_line_endpoint_keeps_bend_and_constrains(self):
        start = LineShape(x1=0, y1=0, x2=100, y2=0, mid=(50, 30))
        s = LineShape(x1=0, y1=0, x2=100, y2=0, mid=(50, 30))
        s.drag_handle(start, 'p2', 120, 20)
        self.assertEqual((s.x2, s.y2), (120, 20))
        self.assertEqual(s.mid, (60, 40))
        s2 = LineShape(x1=0, y1=0, x2=100, y2=0)
        s2.drag_handle(LineShape(x1=0, y1=0, x2=100, y2=0), 'p2', 80, 70, constrain=True)
        self.assertEqual((s2.x2, s2.y2), (80, 80))

    def test_arrow_head_points_at_tip(self):
        s = LineShape(width=4, x1=0, y1=0, x2=100, y2=0, arrow=True)
        tip, left, right, base = s.arrow_head()
        self.assertEqual(tip, (100, 0))
        self.assertLess(base[0], 100)
        self.assertAlmostEqual(left[1], -right[1])
        self.assertTrue(s.hit(97, 0, 0))

    def test_curved_arrow_shaft_is_exact_subcurve(self):
        s = LineShape(width=4, x1=0, y1=0, x2=200, y2=0, mid=(100, 60), arrow=True)
        start, c, end = s.shaft()
        tip, _l, _r, base = s.arrow_head()
        self.assertEqual(start, (0, 0))
        self.assertAlmostEqual(math.hypot(end[0] - 200, end[1]), math.hypot(base[0] - 200, base[1]),
                               places=3)
        # the sub-curve coincides with the original at its own midpoint
        sub = LineShape(x1=0, y1=0, x2=end[0], y2=end[1],
                        mid=(0.25 * 0 + 0.5 * c[0] + 0.25 * end[0], 0.5 * c[1] + 0.25 * end[1]))
        px, py = sub.point_at(0.5)
        self.assertLess(m.dist_point_polyline(px, py, s.sample(400)), 0.5)
        straight = LineShape(width=4, x1=0, y1=0, x2=100, y2=0, arrow=True)
        self.assertIsNone(straight.shaft()[1])
        self.assertEqual(straight.shaft()[2], straight.arrow_head()[3])

    def test_line_degenerate(self):
        self.assertTrue(LineShape(x1=1, y1=1, x2=2, y2=1).is_degenerate())
        self.assertFalse(LineShape(x1=1, y1=1, x2=20, y2=1).is_degenerate())

    def test_rect_hit_border_vs_fill(self):
        r = RectShape(width=2, x0=10, y0=10, x1=110, y1=60)
        self.assertTrue(r.hit(10, 30, 2))
        self.assertTrue(r.hit(60, 60, 2))
        self.assertFalse(r.hit(60, 35, 2))
        r.fill = (1, 0, 0, 1)
        self.assertTrue(r.hit(60, 35, 2))
        self.assertFalse(r.hit(200, 35, 2))

    def test_oval_hit(self):
        o = OvalShape(width=2, x0=0, y0=0, x1=200, y1=100)
        self.assertTrue(o.hit(200, 50, 2))
        self.assertTrue(o.hit(100, 0, 2))
        self.assertFalse(o.hit(100, 50, 2))
        self.assertFalse(o.hit(195, 95, 2))   # bbox corner, outside the ellipse
        o.fill = (0, 0, 1, 1)
        self.assertTrue(o.hit(100, 50, 2))

    def test_box_handles_and_resize_flip(self):
        r = RectShape(x0=10, y0=10, x1=50, y1=40)
        self.assertEqual([n for n, _ in r.handles()], list(m.BOX_HANDLES))
        start = RectShape(x0=10, y0=10, x1=50, y1=40)
        r.drag_handle(start, 'se', 70, 90)
        self.assertEqual(r.bounds(), (10, 10, 70, 90))
        # drag the nw corner past the se corner: box flips, anchor stays at se
        r.drag_handle(start, 'nw', 80, 60)
        self.assertEqual(r.bounds(), (50, 40, 80, 60))
        r.drag_handle(start, 'e', 30, 999)
        self.assertEqual(r.bounds(), (10, 10, 30, 40))
        r.drag_handle(start, 'n', 999, 0)
        self.assertEqual(r.bounds(), (10, 0, 50, 40))
        r.drag_handle(start, 'se', 70, 20, constrain=True)
        self.assertEqual(r.bounds(), (10, 10, 70, 70))

    def test_move_from(self):
        start = RectShape(x0=10, y0=10, x1=50, y1=40)
        r = RectShape(x0=10, y0=10, x1=50, y1=40)
        r.move_from(start, 5, -5)
        self.assertEqual(r.bounds(), (15, 5, 55, 35))
        r.move_from(start, 1, 1)
        self.assertEqual(r.bounds(), (11, 11, 51, 41))
        hl = HighlighterShape(points=[(0, 0), (10, 10)])
        hl2 = HighlighterShape(points=[(0, 0), (10, 10)])
        hl2.move_from(hl, 3, 4)
        self.assertEqual(hl2.points, [(3, 4), (13, 14)])

    def test_text_bounds_and_hit(self):
        t = TextShape(x=10, y=10, text='hello', size=20)
        x0, y0, x1, y1 = t.bounds()
        self.assertLess(x0, 10)
        self.assertGreater(x1, 10 + 20)
        self.assertTrue(t.hit(15, 15, 0))
        self.assertFalse(t.hit(500, 15, 0))
        t.ext_w, t.ext_h = 100, 30
        self.assertEqual(t.extents(), (100, 30))

    def test_text_rotation_keeps_centre(self):
        t = TextShape(x=10, y=10, text='hi', size=20, ext_w=40, ext_h=20)
        t.map_points(lambda x, y: m.rotate_point(x, y, 200, 100, True))
        cx, cy = t.x + 20, t.y + 10
        self.assertEqual((cx, cy), m.rotate_point(30, 20, 200, 100, True))

    def test_highlighter_hit(self):
        h = HighlighterShape(width=16, points=[(0, 0), (100, 0)])
        self.assertTrue(h.hit(50, 7, 1))
        self.assertFalse(h.hit(50, 20, 1))
        self.assertTrue(HighlighterShape(points=[]).is_degenerate())


class DocumentTest(unittest.TestCase):
    def test_size_and_rotation(self):
        d = Document(200, 100)
        self.assertEqual(d.size, (200, 100))
        d.rotate(True)
        self.assertEqual(d.size, (100, 200))
        self.assertEqual(d.rotation, 1)
        d.rotate(False)
        d.rotate(False)
        self.assertEqual(d.rotation, 3)

    def test_rotate_maps_shapes_and_crop(self):
        d = Document(200, 100)
        d.shapes.append(RectShape(x0=10, y0=20, x1=40, y1=60))
        d.crop = Rect(0, 0, 100, 50)
        d.rotate(True)
        self.assertEqual(d.shapes[0].bounds(), (40, 10, 80, 40))
        self.assertEqual(d.crop.as_tuple(), (50, 0, 50, 100))
        for _ in range(3):
            d.rotate(True)
        self.assertEqual(d.shapes[0].bounds(), (10, 20, 40, 60))
        self.assertEqual(d.crop.as_tuple(), (0, 0, 100, 50))

    def test_set_crop_full_is_none(self):
        d = Document(200, 100)
        d.set_crop(Rect(0, 0, 200, 100))
        self.assertIsNone(d.crop)
        d.set_crop(Rect(1, 0, 199, 100))
        self.assertEqual(d.output_rect.as_tuple(), (1, 0, 199, 100))

    def test_hit_test_topmost(self):
        d = Document(200, 100)
        d.shapes.append(RectShape(x0=0, y0=0, x1=100, y1=100, fill=(1, 0, 0, 1)))
        d.shapes.append(RectShape(x0=50, y0=50, x1=150, y1=100, fill=(0, 1, 0, 1)))
        self.assertEqual(d.hit_test(75, 75, 1), 1)
        self.assertEqual(d.hit_test(25, 25, 1), 0)
        self.assertIsNone(d.hit_test(190, 10, 1))

    def test_snapshot_is_deep(self):
        d = Document(10, 10)
        d.shapes.append(RectShape(x0=0, y0=0, x1=5, y1=5))
        snap = d.snapshot()
        d.shapes[0].x1 = 9
        self.assertNotEqual(d.snapshot(), snap)
        d.restore(snap)
        self.assertEqual(d.shapes[0].x1, 5)
        d.shapes[0].x1 = 7
        self.assertEqual(snap.shapes[0].x1, 5)

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            Document(0, 10)


class HistoryTest(unittest.TestCase):
    def test_undo_redo(self):
        h = History()
        self.assertFalse(h.can_undo)
        self.assertIsNone(h.undo('x'))
        h.push('a')
        h.push('b')
        self.assertEqual(h.undo('c'), 'b')
        self.assertEqual(h.undo('b'), 'a')
        self.assertTrue(h.can_redo)
        self.assertEqual(h.redo('a'), 'b')
        h.push('z')
        self.assertFalse(h.can_redo)

    def test_unlimited(self):
        h = History()
        for i in range(5000):
            h.push(i)
        cur = 5000
        for i in reversed(range(5000)):
            prev = h.undo(cur)
            self.assertEqual(prev, i)
            cur = prev


class CropSessionTest(unittest.TestCase):
    def drag(self, c, handle, frm, to, **kw):
        c.begin(handle, *frm)
        c.update(*to, **kw)
        c.end()

    def test_starts_full_and_has_8_handles(self):
        c = CropSession(400, 300)
        self.assertEqual(c.rect.as_tuple(), (0, 0, 400, 300))
        self.assertEqual(len(c.handle_positions()), 8)

    def test_handle_at(self):
        c = CropSession(400, 300, Rect(100, 100, 200, 100))
        self.assertEqual(c.handle_at(101, 99, 5), 'nw')
        self.assertEqual(c.handle_at(300, 200, 5), 'se')
        self.assertEqual(c.handle_at(200, 100, 5), 'n')
        self.assertEqual(c.handle_at(150, 200, 5), 's')   # anywhere on the edge
        self.assertEqual(c.handle_at(299, 150, 5), 'e')
        self.assertEqual(c.handle_at(200, 150, 5), 'move')
        self.assertIsNone(c.handle_at(10, 10, 5))

    def test_resize_corner_and_edge(self):
        c = CropSession(400, 300)
        self.drag(c, 'nw', (0, 0), (50, 40))
        self.assertEqual(c.rect.as_tuple(), (50, 40, 350, 260))
        self.drag(c, 'e', (400, 150), (300, 150))
        self.assertEqual(c.rect.as_tuple(), (50, 40, 250, 260))
        self.drag(c, 's', (100, 300), (100, 250))
        self.assertEqual(c.rect.as_tuple(), (50, 40, 250, 210))

    def test_grab_offset_does_not_jump(self):
        c = CropSession(400, 300, Rect(100, 100, 100, 100))
        # grabbed 3 px off the edge; moving 10 px moves the edge 10 px
        self.drag(c, 'w', (97, 150), (107, 150))
        self.assertEqual(c.rect.x, 110)

    def test_clamped_to_image(self):
        c = CropSession(400, 300, Rect(100, 100, 100, 100))
        self.drag(c, 'se', (200, 200), (900, 900))
        self.assertEqual(c.rect.as_tuple(), (100, 100, 300, 200))
        self.drag(c, 'nw', (100, 100), (-50, -70))
        self.assertEqual(c.rect.as_tuple(), (0, 0, 400, 300))

    def test_min_1x1(self):
        c = CropSession(400, 300, Rect(100, 100, 100, 100))
        self.drag(c, 'w', (100, 150), (500, 150))
        self.assertEqual(c.rect.w, 1)
        self.assertEqual(c.rect.x, 199)
        self.drag(c, 'n', (150, 100), (150, 900))
        self.assertEqual(c.rect.h, 1)
        self.assertGreaterEqual(c.rect.w, 1)
        c2 = CropSession(400, 300, Rect(10, 10, 0, 0))
        self.assertEqual((c2.rect.w, c2.rect.h), (1, 1))

    def test_move_clamped(self):
        c = CropSession(400, 300, Rect(100, 100, 100, 100))
        self.drag(c, 'move', (150, 150), (170, 140))
        self.assertEqual(c.rect.as_tuple(), (120, 90, 100, 100))
        self.drag(c, 'move', (150, 150), (2000, -2000))
        self.assertEqual(c.rect.as_tuple(), (300, 0, 100, 100))

    def test_snap_to_borders(self):
        c = CropSession(400, 300, Rect(100, 100, 100, 100))
        self.drag(c, 'nw', (100, 100), (4, 5), snap=6)
        self.assertEqual((c.rect.x, c.rect.y), (0, 0))
        self.drag(c, 'e', (200, 150), (395, 150), snap=6)
        self.assertEqual(c.rect.right, 400)
        c = CropSession(400, 300, Rect(100, 100, 100, 100))
        self.drag(c, 'w', (100, 150), (10, 150), snap=6)
        self.assertEqual(c.rect.x, 10)   # outside the snap distance: no snap
        c = CropSession(400, 300, Rect(100, 100, 100, 100))
        self.drag(c, 'move', (150, 150), (345, 54), snap=6)
        self.assertEqual(c.rect.as_tuple(), (300, 0, 100, 100))

    def test_shift_keeps_aspect_on_corner(self):
        c = CropSession(1000, 1000, Rect(100, 100, 200, 100))   # 2:1
        self.drag(c, 'se', (300, 200), (500, 210), keep_aspect=True)
        self.assertEqual(c.rect.as_tuple(), (100, 100, 400, 200))
        self.drag(c, 'nw', (100, 100), (300, 100), keep_aspect=True)
        r = c.rect
        self.assertEqual((r.right, r.bottom), (500, 300))  # anchor kept
        self.assertAlmostEqual(r.w / r.h, 2.0, delta=0.02)

    def test_shift_aspect_clamped_to_image(self):
        c = CropSession(400, 300, Rect(100, 100, 100, 50))   # 2:1
        self.drag(c, 'se', (200, 150), (2000, 2000), keep_aspect=True)
        r = c.rect
        self.assertLessEqual(r.right, 400)
        self.assertLessEqual(r.bottom, 300)
        self.assertEqual((r.x, r.y), (100, 100))
        self.assertAlmostEqual(r.w / r.h, 2.0, delta=0.02)
        self.assertEqual(r.as_tuple(), (100, 100, 300, 150))

    def test_shift_on_edge_is_plain_resize(self):
        c = CropSession(400, 300, Rect(100, 100, 100, 50))
        self.drag(c, 'e', (200, 120), (250, 120), keep_aspect=True)
        self.assertEqual(c.rect.as_tuple(), (100, 100, 150, 50))

    def test_integer_pixels(self):
        c = CropSession(400, 300)
        self.drag(c, 'nw', (0, 0), (10.4, 20.6))
        for v in c.rect.as_tuple():
            self.assertIsInstance(v, int)
        self.assertEqual((c.rect.x, c.rect.y), (10, 21))

    def test_rotate_session(self):
        c = CropSession(400, 300, Rect(10, 20, 100, 50))
        c.rotate(True)
        self.assertEqual((c.W, c.H), (300, 400))
        self.assertEqual(c.rect.as_tuple(), (230, 10, 50, 100))


class ViewTransformTest(unittest.TestCase):
    def test_fit_and_roundtrip(self):
        t = m.fit_transform(Rect(0, 0, 2000, 1000), 1048, 548, margin=24)
        self.assertAlmostEqual(t.scale, 0.5)
        self.assertEqual(t.to_widget(0, 0), (24, 24))
        x, y = t.to_image(*t.to_widget(123, 456))
        self.assertAlmostEqual(x, 123)
        self.assertAlmostEqual(y, 456)

    def test_no_upscale_and_crop_origin(self):
        t = m.fit_transform(Rect(50, 60, 100, 100), 800, 600)
        self.assertEqual(t.scale, 1.0)
        self.assertEqual(t.to_widget(50, 60), (350, 250))


if __name__ == '__main__':
    unittest.main()
