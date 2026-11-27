"""Markup v2 model maths: arrowheads, new shapes, handles, text box, freehand."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app'))

from macshot.markup.model import (LOUPE_MAG_MAX, LOUPE_MAG_MIN, POLY_MAX, POLY_MIN,  # noqa: E402
                                  STAR_MAX, STAR_MIN, BubbleShape, Document,
                                  FreehandShape, LineShape, LoupeShape, PolygonShape,
                                  RoundRectShape, SpotlightShape, StarShape, TextShape,
                                  bubble_outline, count_from_x, count_handle_x, dist,
                                  loupe_mag_angle, loupe_mag_from_angle, point_in_polygon,
                                  polygon_vertices, smooth_points, star_vertices)

TOL = 4


class ArrowheadTest(unittest.TestCase):
    def test_kind_reflects_heads(self):
        self.assertEqual(LineShape(x2=10).kind, 'line')
        self.assertEqual(LineShape(x2=10, arrow=True).kind, 'arrow')
        self.assertEqual(LineShape(x2=10, arrow_start=True).kind, 'arrow')

    def test_straight_both_heads_cut_both_ends(self):
        s = LineShape(x1=0, y1=0, x2=200, y2=0, width=4, arrow=True, arrow_start=True)
        heads = s.heads()
        self.assertEqual(len(heads), 2)
        start_tip = heads[0][0]
        end_tip = heads[1][0]
        self.assertEqual(start_tip, (0, 0))
        self.assertEqual(end_tip, (200, 0))
        (ax, ay), c, (bx, by) = s.shaft()
        self.assertIsNone(c)
        self.assertAlmostEqual(ax, 16)     # head length = max(12, 4 * width)
        self.assertAlmostEqual(bx, 184)
        self.assertTrue(s.hit(3, 0, 1))    # inside the start head
        self.assertTrue(s.hit(197, 0, 1))

    def test_start_head_points_backwards(self):
        s = LineShape(x1=0, y1=0, x2=100, y2=0, arrow_start=True)
        tip, left, right, base = s.arrow_head(False)
        self.assertEqual(tip, (0, 0))
        self.assertGreater(base[0], 0)
        self.assertEqual(s.end_direction(False), (-1.0, 0.0))

    def test_short_line_heads_share_the_length(self):
        s = LineShape(x1=0, y1=0, x2=20, y2=0, width=4, arrow=True, arrow_start=True)
        (ax, _), _c, (bx, _) = s.shaft()
        self.assertLessEqual(ax, bx + 1e-9)

    def test_curved_both_heads_sub_curve(self):
        s = LineShape(x1=0, y1=0, x2=200, y2=0, mid=(100, 60), arrow=True, arrow_start=True)
        start, c, end = s.shaft()
        head_len = dist(*s.arrow_head(True)[3], 200, 0)
        self.assertAlmostEqual(dist(*end, 200, 0), head_len, places=3)
        self.assertAlmostEqual(dist(*start, 0, 0), head_len, places=3)
        # the sub-curve's control point lies on the original curve's tangents
        self.assertGreater(c[1], 60)


class CountHandleTest(unittest.TestCase):
    def test_round_trip(self):
        for n in range(STAR_MIN, STAR_MAX + 1):
            x = count_handle_x(n, STAR_MIN, STAR_MAX, 100, 300)
            self.assertEqual(count_from_x(x, STAR_MIN, STAR_MAX, 100, 300), n)

    def test_clamped(self):
        self.assertEqual(count_from_x(-50, 3, 12, 0, 100), 3)
        self.assertEqual(count_from_x(500, 3, 12, 0, 100), 12)


class StarPolygonTest(unittest.TestCase):
    def test_star_vertices(self):
        v = star_vertices(0, 0, 200, 200, 5)
        self.assertEqual(len(v), 10)
        self.assertAlmostEqual(v[0][0], 100)
        self.assertAlmostEqual(v[0][1], 0)
        self.assertAlmostEqual(dist(*v[1], 100, 100), 45)

    def test_polygon_vertices(self):
        v = polygon_vertices(0, 0, 100, 100, 4)
        self.assertEqual(len(v), 4)
        for x, y in v:
            self.assertAlmostEqual(dist(x, y, 50, 50), 50)

    def test_points_handle_changes_count(self):
        s = StarShape(x0=0, y0=0, x1=200, y1=100)
        name = 'points'
        hx, hy = dict(s.handles())[name]
        self.assertEqual(s.handle_at(hx, hy, TOL), name)
        start = StarShape(**s.__dict__)
        s.drag_handle(start, name, count_handle_x(8, STAR_MIN, STAR_MAX, 0, 200), hy)
        self.assertEqual(s.points, 8)
        self.assertEqual(len(s.vertices()), 16)

    def test_sides_handle(self):
        s = PolygonShape(x0=0, y0=0, x1=200, y1=100)
        start = PolygonShape(**s.__dict__)
        s.drag_handle(start, 'sides', count_handle_x(3, POLY_MIN, POLY_MAX, 0, 200), 50)
        self.assertEqual(s.sides, 3)
        s.drag_handle(start, 'sides', 1000, 50)
        self.assertEqual(s.sides, POLY_MAX)

    def test_hit_outline_and_fill(self):
        s = PolygonShape(x0=0, y0=0, x1=100, y1=100, sides=4, width=2)
        self.assertTrue(s.hit(50, 1, TOL))       # top vertex
        self.assertFalse(s.hit(50, 50, TOL))     # inside, unfilled
        s.fill = (1, 0, 0, 1)
        self.assertTrue(s.hit(50, 50, TOL))
        self.assertFalse(s.hit(3, 3, 1))          # corner of bbox, outside diamond

    def test_point_in_polygon(self):
        sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
        self.assertTrue(point_in_polygon(5, 5, sq))
        self.assertFalse(point_in_polygon(15, 5, sq))


class RoundRectTest(unittest.TestCase):
    def test_radius_handle_clamped(self):
        s = RoundRectShape(x0=0, y0=0, x1=100, y1=40, radius=10)
        self.assertEqual(dict(s.handles())['radius'], (10, 0))
        start = RoundRectShape(**s.__dict__)
        s.drag_handle(start, 'radius', 15, 0)
        self.assertEqual(s.radius, 15)
        s.drag_handle(start, 'radius', 90, 0)
        self.assertEqual(s.radius, 20)            # half the short side
        s.drag_handle(start, 'radius', -5, 0)
        self.assertEqual(s.radius, 0)

    def test_corner_handle_still_resizes(self):
        s = RoundRectShape(x0=0, y0=0, x1=100, y1=40)
        start = RoundRectShape(**s.__dict__)
        s.drag_handle(start, 'se', 150, 80)
        self.assertEqual(s.bounds(), (0, 0, 150, 80))


class BubbleTest(unittest.TestCase):
    def test_default_tail_below(self):
        s = BubbleShape(x0=0, y0=0, x1=200, y1=100)
        tx, ty = s.tail_point()
        self.assertGreater(ty, 100)
        out = s.outline()
        self.assertIn((tx, ty), out)

    def test_tail_handle_moves_tail_to_any_side(self):
        s = BubbleShape(x0=0, y0=0, x1=200, y1=100)
        start = BubbleShape(**s.__dict__)
        s.drag_handle(start, 'tail', 300, 50)
        self.assertEqual(s.tail_point(), (300, 50))
        out = s.outline()
        self.assertIn((300, 50), out)
        # the wedge's base is on the right edge
        i = out.index((300, 50))
        self.assertEqual(out[i - 1][0], 200)
        self.assertEqual(out[i + 1][0], 200)

    def test_tail_inside_gives_plain_box(self):
        out = bubble_outline(0, 0, 200, 100, 100, 50)
        self.assertNotIn((100, 50), out)

    def test_tail_moves_with_shape_and_rotation(self):
        s = BubbleShape(x0=0, y0=0, x1=200, y1=100, tail=(50, 150))
        start = BubbleShape(**s.__dict__)
        s.move_from(start, 10, 20)
        self.assertEqual(s.tail, (60, 170))
        doc = Document(400, 300)
        doc.shapes.append(BubbleShape(x0=0, y0=0, x1=200, y1=100, tail=(50, 150)))
        doc.rotate(True)
        self.assertEqual(doc.shapes[0].tail, (150, 50))

    def test_hit(self):
        s = BubbleShape(x0=0, y0=0, x1=200, y1=100, tail=(50, 160), width=2)
        self.assertTrue(s.hit(100, 0, TOL))
        self.assertFalse(s.hit(100, 50, TOL))
        s.fill = (1, 1, 1, 1)
        self.assertTrue(s.hit(100, 50, TOL))
        self.assertTrue(s.hit(50, 150, TOL))      # inside the tail


class SpotlightTest(unittest.TestCase):
    def test_hit_only_on_edge(self):
        s = SpotlightShape(x0=0, y0=0, x1=200, y1=100)
        self.assertFalse(s.has_fill)
        self.assertTrue(s.hit(0, 50, TOL))
        self.assertFalse(s.hit(100, 50, TOL))
        self.assertFalse(s.hit(300, 50, TOL))


class LoupeTest(unittest.TestCase):
    def test_mag_angle_round_trip(self):
        for m in (LOUPE_MAG_MIN, 2.0, 4.5, LOUPE_MAG_MAX):
            self.assertAlmostEqual(loupe_mag_from_angle(loupe_mag_angle(m)), m, places=2)

    def test_lower_half_snaps_to_ends(self):
        self.assertEqual(loupe_mag_from_angle(math.pi / 4), LOUPE_MAG_MAX)
        self.assertEqual(loupe_mag_from_angle(3 * math.pi / 4), LOUPE_MAG_MIN)

    def test_handles(self):
        s = LoupeShape(cx=100, cy=100, r=50, mag=2.0)
        h = dict(s.handles())
        self.assertAlmostEqual(dist(*h['size'], 100, 100), 50)
        self.assertAlmostEqual(dist(*h['mag'], 100, 100), 50)
        start = LoupeShape(**s.__dict__)
        s.drag_handle(start, 'size', 100, 180)
        self.assertEqual(s.r, 80)
        s.drag_handle(start, 'mag', 150, 100)       # 3 o'clock = max
        self.assertEqual(s.mag, LOUPE_MAG_MAX)
        s.drag_handle(start, 'mag', 100, 0)         # 12 o'clock = middle
        self.assertAlmostEqual(s.mag, (LOUPE_MAG_MIN + LOUPE_MAG_MAX) / 2, places=2)

    def test_hit_and_degenerate(self):
        s = LoupeShape(cx=100, cy=100, r=50)
        self.assertTrue(s.hit(100, 100, TOL))
        self.assertFalse(s.hit(200, 100, TOL))
        self.assertTrue(LoupeShape(r=2).is_degenerate())

    def test_rotation_moves_centre(self):
        doc = Document(400, 300)
        doc.shapes.append(LoupeShape(cx=10, cy=20, r=5))
        doc.rotate(True)
        self.assertEqual((doc.shapes[0].cx, doc.shapes[0].cy), (280, 10))


class TextBoxTest(unittest.TestCase):
    def test_resize_handle_sets_box_width(self):
        t = TextShape(x=10, y=10, text='hello world', size=20)
        name, (hx, hy) = t.handles()[0]
        self.assertEqual(name, 'e')
        start = TextShape(**t.__dict__)
        t.drag_handle(start, 'e', 10 + 5 + 120, hy)
        self.assertEqual(t.box_w, 120)
        t.drag_handle(start, 'e', 0, hy)
        self.assertEqual(t.box_w, 20)               # at least one em

    def test_estimated_wrap_height(self):
        t = TextShape(text='x' * 20, size=10, box_w=60)
        w, h = t.extents()
        self.assertEqual(w, 60)
        self.assertEqual(h, 2 * 12.5)


class FreehandTest(unittest.TestCase):
    def test_pressure_width(self):
        f = FreehandShape(points=[(0, 0), (10, 0)], pressures=[0.0, 1.0], width=10)
        self.assertAlmostEqual(f.width_at(0), 3)
        self.assertAlmostEqual(f.width_at(1), 13)
        self.assertEqual(FreehandShape(width=5).width_at(0), 5)

    def test_smooth_keeps_ends(self):
        pts = [(0, 0), (10, 10), (20, 0), (30, 10)]
        sm = smooth_points(pts)
        self.assertEqual(sm[0], (0, 0))
        self.assertEqual(sm[-1], (30, 10))
        self.assertGreater(len(sm), len(pts))

    def test_hit_and_degenerate(self):
        f = FreehandShape(points=[(0, 0), (100, 0)], width=4)
        self.assertTrue(f.hit(50, 3, 2))
        self.assertFalse(f.hit(50, 20, 2))
        self.assertTrue(FreehandShape(points=[(0, 0)]).is_degenerate())


if __name__ == '__main__':
    unittest.main()
