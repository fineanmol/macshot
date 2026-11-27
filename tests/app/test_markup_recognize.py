import math
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app'))

from macshot.markup.recognize import (bbox, closed_corners, ellipse_error,  # noqa: E402
                                      path_length, recognize, resample, simplify)


def polyline(corners, step=3.0, close=True):
    pts = []
    cs = list(corners) + ([corners[0]] if close else [])
    for (ax, ay), (bx, by) in zip(cs, cs[1:]):
        n = max(1, int(math.hypot(bx - ax, by - ay) / step))
        for i in range(n):
            t = i / n
            pts.append((ax + (bx - ax) * t, ay + (by - ay) * t))
    pts.append(cs[-1])
    return pts


def jitter(pts, amount, seed=1):
    rnd = random.Random(seed)
    return [(x + rnd.uniform(-amount, amount), y + rnd.uniform(-amount, amount)) for x, y in pts]


def ellipse(cx, cy, rx, ry, n=80, start=0.3, overshoot=0.05):
    end = 2 * math.pi * (1 + overshoot)
    return [(cx + rx * math.cos(start + end * i / n), cy + ry * math.sin(start + end * i / n))
            for i in range(n + 1)]


def star_pts(cx, cy, r, n, inner=0.45):
    out = []
    for i in range(2 * n):
        rr = r if i % 2 == 0 else r * inner
        a = -math.pi / 2 + i * math.pi / n
        out.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return out


def regular(cx, cy, r, n, rot=-math.pi / 2):
    return [(cx + r * math.cos(rot + 2 * math.pi * i / n), cy + r * math.sin(rot + 2 * math.pi * i / n))
            for i in range(n)]


class HelpersTest(unittest.TestCase):
    def test_resample_even_spacing(self):
        rs = resample([(0, 0), (100, 0)], 11)
        self.assertEqual(len(rs), 11)
        for i, (x, y) in enumerate(rs):
            self.assertAlmostEqual(x, i * 10, places=6)
            self.assertEqual(y, 0)

    def test_simplify_keeps_corners(self):
        pts = polyline([(0, 0), (100, 0), (100, 100)], close=False)
        self.assertEqual(simplify(pts, 2), [(0, 0), (100.0, 0.0), (100, 100)])

    def test_closed_corners_of_square(self):
        ring = closed_corners(resample(polyline([(0, 0), (100, 0), (100, 80), (0, 80)]), 64), 6)
        self.assertEqual(len(ring), 4)

    def test_metrics(self):
        self.assertEqual(bbox([(1, 5), (3, 2)]), (1, 2, 3, 5))
        self.assertAlmostEqual(path_length([(0, 0), (3, 4), (3, 10)]), 11)
        self.assertLess(ellipse_error(ellipse(50, 50, 40, 20, overshoot=0), (10, 30, 90, 70)), 0.01)


class RecognizeTest(unittest.TestCase):
    def kind(self, pts):
        r = recognize(pts)
        return r[0] if r else None

    def test_line(self):
        r = recognize(jitter(polyline([(10, 10), (200, 120)], close=False), 1.5))
        self.assertEqual(r[0], 'line')
        x1, y1, x2, y2 = r[1]
        self.assertLess(math.hypot(x1 - 10, y1 - 10), 4)
        self.assertLess(math.hypot(x2 - 200, y2 - 120), 4)

    def test_rough_rectangles(self):
        for seed in range(6):
            pts = jitter(polyline([(20, 20), (220, 24), (218, 140), (22, 136)]), 3, seed)
            r = recognize(pts)
            self.assertEqual(r[0], 'rect', seed)
            x0, y0, x1, y1 = r[1]
            self.assertLess(abs(x0 - 20), 6)
            self.assertLess(abs(x1 - 220), 6)

    def test_rectangle_not_quite_closed(self):
        pts = polyline([(20, 20), (220, 20), (220, 140), (20, 140), (20, 32)], close=False)
        self.assertEqual(self.kind(jitter(pts, 2)), 'rect')

    def test_ovals(self):
        for seed in range(6):
            pts = jitter(ellipse(150, 100, 120, 60), 2.5, seed)
            self.assertEqual(self.kind(pts), 'oval', seed)
        self.assertEqual(self.kind(ellipse(100, 100, 50, 50, overshoot=-0.04)), 'oval')

    def test_star(self):
        for n in (5, 6):
            r = recognize(jitter(polyline(star_pts(150, 150, 100, n)), 1.5))
            self.assertEqual(r[0], 'star', n)
            self.assertEqual(r[2], n)

    def test_polygons(self):
        r = recognize(jitter(polyline(regular(150, 150, 100, 3)), 1.5))
        self.assertEqual((r[0], r[2]), ('polygon', 3))
        r = recognize(jitter(polyline(regular(150, 150, 100, 5)), 1.5))
        self.assertEqual((r[0], r[2]), ('polygon', 5))
        diamond = regular(150, 150, 100, 4, rot=0)
        r = recognize(jitter(polyline(diamond), 1.5))
        self.assertEqual((r[0], r[2]), ('polygon', 4))

    def test_arrow(self):
        shaft = polyline([(20, 200), (220, 60)], close=False)
        # head drawn in one go: back along one barb, across to the other, up to the tip
        head = polyline([(220, 60), (190, 62), (205, 92), (220, 60)], close=False)
        r = recognize(jitter(shaft + head, 1.0))
        self.assertEqual(r[0], 'arrow')
        x1, y1, x2, y2 = r[1]
        self.assertLess(math.hypot(x1 - 20, y1 - 200), 6)
        self.assertLess(math.hypot(x2 - 220, y2 - 60), 8)

    def test_scribble_and_dots_are_not_shapes(self):
        rnd = random.Random(4)
        scribble = [(rnd.uniform(0, 200), rnd.uniform(0, 200)) for _ in range(40)]
        self.assertIsNone(recognize(scribble))
        self.assertIsNone(recognize([(5, 5), (6, 6)]))
        self.assertIsNone(recognize([(5, 5)]))
        # an S curve is neither a line nor closed
        s = [(x, 60 * math.sin(x / 30)) for x in range(0, 200, 3)]
        self.assertIsNone(recognize(s))


if __name__ == '__main__':
    unittest.main()
