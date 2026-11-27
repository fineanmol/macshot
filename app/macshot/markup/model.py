"""Pure Markup model: geometry, shapes, hit-testing, crop maths, rotation, undo.

No Gtk / gi imports here, so everything in this module is unit-testable
headless. All coordinates are image pixels in the *rotated full image* frame:
the base image turned by ``Document.rotation`` quarter turns clockwise, before
any crop. A crop is a rectangle in that same frame, so annotations outside the
crop keep their coordinates and come back on Undo / Revert.
"""

import copy
import math
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Colours (r, g, b, a) floats in 0..1
# ---------------------------------------------------------------------------

PALETTE = (
    (0.93, 0.16, 0.16, 1.0),   # red (macOS Markup default)
    (1.00, 0.55, 0.00, 1.0),   # orange
    (1.00, 0.84, 0.00, 1.0),   # yellow
    (0.20, 0.73, 0.29, 1.0),   # green
    (0.10, 0.45, 0.95, 1.0),   # blue
    (0.58, 0.25, 0.85, 1.0),   # purple
    (1.00, 0.18, 0.60, 1.0),   # pink
    (0.00, 0.00, 0.00, 1.0),   # black
    (0.50, 0.50, 0.50, 1.0),   # grey
    (1.00, 1.00, 1.00, 1.0),   # white
)

DEFAULT_STROKE = PALETTE[0]
HIGHLIGHT_ALPHA = 0.4
HIGHLIGHT_WIDTH_FACTOR = 4.0
MIN_HIGHLIGHT_WIDTH = 10.0


def highlighter_width(line_width):
    return max(MIN_HIGHLIGHT_WIDTH, line_width * HIGHLIGHT_WIDTH_FACTOR)


# ---------------------------------------------------------------------------
# Small geometry helpers
# ---------------------------------------------------------------------------

def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def dist(ax, ay, bx, by):
    return math.hypot(bx - ax, by - ay)


def dist_point_segment(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 == 0:
        return dist(px, py, ax, ay)
    t = clamp(((px - ax) * dx + (py - ay) * dy) / l2, 0.0, 1.0)
    return dist(px, py, ax + t * dx, ay + t * dy)


def dist_point_polyline(px, py, pts):
    if not pts:
        return math.inf
    if len(pts) == 1:
        return dist(px, py, *pts[0])
    return min(dist_point_segment(px, py, *pts[i], *pts[i + 1])
               for i in range(len(pts) - 1))


def constrain_45(ax, ay, x, y):
    """Snap the direction a->(x, y) to the nearest multiple of 45 degrees."""
    dx, dy = x - ax, y - ay
    length = math.hypot(dx, dy)
    if length == 0:
        return x, y
    ang = math.atan2(dy, dx)
    step = math.pi / 4
    snapped = round(ang / step) * step
    if round(ang / step) % 2:          # diagonal: keep the larger extent
        d = max(abs(dx), abs(dy))
        return (ax + math.copysign(d, math.cos(snapped)),
                ay + math.copysign(d, math.sin(snapped)))
    if round(math.cos(snapped)) != 0:      # horizontal
        return x, ay
    return ax, y                           # vertical


def constrain_square(ax, ay, x, y):
    """Make the box from anchor a to (x, y) square, following the larger side."""
    dx, dy = x - ax, y - ay
    d = max(abs(dx), abs(dy))
    sx = -1 if dx < 0 else 1
    sy = -1 if dy < 0 else 1
    return ax + sx * d, ay + sy * d


def rotate_point(x, y, w, h, cw=True):
    """Map a point of a w x h image to the image turned 90 degrees."""
    if cw:
        return h - y, x
    return y, w - x


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h

    def contains(self, px, py):
        return self.x <= px <= self.right and self.y <= py <= self.bottom

    def as_tuple(self):
        return (self.x, self.y, self.w, self.h)

    @staticmethod
    def from_points(x0, y0, x1, y1):
        return Rect(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))


def rotate_rect(r, w, h, cw=True):
    """Rotate rect r of a w x h image by 90 degrees; result is normalised."""
    ax, ay = rotate_point(r.x, r.y, w, h, cw)
    bx, by = rotate_point(r.right, r.bottom, w, h, cw)
    return Rect.from_points(ax, ay, bx, by)


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------

@dataclass
class Shape:
    stroke: tuple = DEFAULT_STROKE
    width: float = 4.0
    dash: bool = False         # dashed outline (shape style)
    shadow: bool = False       # drop shadow (shape style)

    kind = 'shape'
    has_fill = False

    def handles(self):
        """[(name, (x, y))] of the resize handles of this shape."""
        return []

    def bounds(self):
        raise NotImplementedError

    def hit(self, x, y, tol):
        raise NotImplementedError

    def map_points(self, fn):
        raise NotImplementedError

    def move_from(self, start, dx, dy):
        """Set self to `start` moved by (dx, dy)."""
        moved = copy.deepcopy(start)
        moved.map_points(lambda px, py: (px + dx, py + dy))
        self.__dict__.update(moved.__dict__)

    def drag_handle(self, start, name, x, y, constrain=False):
        """Set self from `start` with handle `name` dragged to (x, y)."""

    def is_degenerate(self):
        return False

    def handle_at(self, x, y, tol):
        best, best_d = None, math.inf
        for name, (hx, hy) in self.handles():
            d = dist(x, y, hx, hy)
            if d <= tol and d < best_d:
                best, best_d = name, d
        return best


@dataclass
class LineShape(Shape):
    """A line or an arrow from p1 to p2. ``mid`` is the green midpoint handle:
    the point the curve passes through at t = 0.5 (None = straight)."""
    x1: float = 0.0
    y1: float = 0.0
    x2: float = 0.0
    y2: float = 0.0
    mid: tuple = None
    arrow: bool = False          # arrowhead at p2
    arrow_start: bool = False    # arrowhead at p1

    @property
    def kind(self):
        return 'arrow' if (self.arrow or self.arrow_start) else 'line'

    def control_point(self):
        """Quadratic Bezier control point, or None when straight."""
        if self.mid is None:
            return None
        mx, my = self.mid
        return (2 * mx - (self.x1 + self.x2) / 2, 2 * my - (self.y1 + self.y2) / 2)

    def midpoint(self):
        if self.mid is not None:
            return self.mid
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)

    def point_at(self, t):
        c = self.control_point()
        if c is None:
            return (self.x1 + (self.x2 - self.x1) * t, self.y1 + (self.y2 - self.y1) * t)
        u = 1 - t
        return (u * u * self.x1 + 2 * u * t * c[0] + t * t * self.x2,
                u * u * self.y1 + 2 * u * t * c[1] + t * t * self.y2)

    def sample(self, n=32):
        if self.mid is None:
            return [(self.x1, self.y1), (self.x2, self.y2)]
        return [self.point_at(i / n) for i in range(n + 1)]

    def end_direction(self, at_end=True):
        """Unit vector of the curve's direction arriving at p2 (or, with
        at_end=False, arriving at p1 when walked backwards)."""
        c = self.control_point()
        if at_end:
            tip, other = (self.x2, self.y2), (self.x1, self.y1)
        else:
            tip, other = (self.x1, self.y1), (self.x2, self.y2)
        bx, by = other if c is None else c
        dx, dy = tip[0] - bx, tip[1] - by
        if math.hypot(dx, dy) < 1e-9:
            dx, dy = tip[0] - other[0], tip[1] - other[1]
        n = math.hypot(dx, dy)
        if n < 1e-9:
            return (1.0, 0.0) if at_end else (-1.0, 0.0)
        return (dx / n, dy / n)

    def arrow_head(self, at_end=True):
        """(tip, left, right, base) of the arrowhead triangle at p2 (or p1)."""
        length = max(12.0, self.width * 4.0)
        chord = max(1.0, dist(self.x1, self.y1, self.x2, self.y2))
        if self.arrow and self.arrow_start:
            chord /= 2
        length = min(length, chord)
        half = max(length * 0.45, self.width * 0.9)
        ux, uy = self.end_direction(at_end)
        tx, ty = (self.x2, self.y2) if at_end else (self.x1, self.y1)
        bx, by = tx - ux * length, ty - uy * length
        px, py = -uy, ux
        return ((tx, ty), (bx + px * half, by + py * half),
                (bx - px * half, by - py * half), (bx, by))

    def heads(self):
        """[(tip, left, right, base)] for each arrowhead."""
        out = []
        if self.arrow_start:
            out.append(self.arrow_head(False))
        if self.arrow:
            out.append(self.arrow_head(True))
        return out

    def _cut_t(self, at_end, length):
        """Curve parameter where the point is `length` from the tip."""
        tip = (self.x2, self.y2) if at_end else (self.x1, self.y1)
        lo, hi = (0.0, 1.0)
        for _ in range(40):
            t = (lo + hi) / 2
            px, py = self.point_at(t)
            far = dist(px, py, *tip) > length
            if at_end:
                if far:
                    lo = t
                else:
                    hi = t
            else:
                if far:
                    hi = t
                else:
                    lo = t
        return lo if at_end else hi

    def shaft(self):
        """(start, control or None, end) of the stroked part: for arrows the
        curve is cut (exactly, by blossoming) where each head begins."""
        start, end = (self.x1, self.y1), (self.x2, self.y2)
        c = self.control_point()
        if not (self.arrow or self.arrow_start):
            return start, c, end
        if c is None:
            if self.arrow_start:
                start = self.arrow_head(False)[3]
            if self.arrow:
                end = self.arrow_head(True)[3]
            return start, None, end
        t0, t1 = 0.0, 1.0
        if self.arrow_start:
            base = self.arrow_head(False)[3]
            t0 = self._cut_t(False, dist(base[0], base[1], self.x1, self.y1))
        if self.arrow:
            base = self.arrow_head(True)[3]
            t1 = self._cut_t(True, dist(base[0], base[1], self.x2, self.y2))
        # control point of the sub-curve [t0, t1]: the blossom B(t0, t1)
        a, b, k = (1 - t0) * (1 - t1), (1 - t0) * t1 + t0 * (1 - t1), t0 * t1
        sub_c = (a * self.x1 + b * c[0] + k * self.x2, a * self.y1 + b * c[1] + k * self.y2)
        return self.point_at(t0), sub_c, self.point_at(t1)

    def handles(self):
        return [('p1', (self.x1, self.y1)), ('p2', (self.x2, self.y2)),
                ('mid', self.midpoint())]

    def bounds(self):
        pts = self.sample()
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def hit(self, x, y, tol):
        d = dist_point_polyline(x, y, self.sample())
        if d <= tol + self.width / 2:
            return True
        for tip, left, right, _ in self.heads():
            if point_in_triangle(x, y, tip, left, right):
                return True
        return False

    def map_points(self, fn):
        self.x1, self.y1 = fn(self.x1, self.y1)
        self.x2, self.y2 = fn(self.x2, self.y2)
        if self.mid is not None:
            self.mid = tuple(fn(*self.mid))

    def drag_handle(self, start, name, x, y, constrain=False):
        if name == 'mid':
            self.x1, self.y1, self.x2, self.y2 = start.x1, start.y1, start.x2, start.y2
            sx, sy = (start.x1 + start.x2) / 2, (start.y1 + start.y2) / 2
            self.mid = None if dist(x, y, sx, sy) < 1.0 else (x, y)
            return
        if name == 'p1':
            if constrain:
                x, y = constrain_45(start.x2, start.y2, x, y)
            dx, dy = x - start.x1, y - start.y1
            self.x1, self.y1, self.x2, self.y2 = x, y, start.x2, start.y2
        elif name == 'p2':
            if constrain:
                x, y = constrain_45(start.x1, start.y1, x, y)
            dx, dy = x - start.x2, y - start.y2
            self.x1, self.y1, self.x2, self.y2 = start.x1, start.y1, x, y
        else:
            return
        # Keep the bend: the midpoint handle follows half the endpoint motion.
        if start.mid is not None:
            self.mid = (start.mid[0] + dx / 2, start.mid[1] + dy / 2)
        else:
            self.mid = None

    def is_degenerate(self):
        return dist(self.x1, self.y1, self.x2, self.y2) < 2.0


def point_in_triangle(px, py, a, b, c):
    def sign(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    p = (px, py)
    d1, d2, d3 = sign(p, a, b), sign(p, b, c), sign(p, c, a)
    neg = d1 < 0 or d2 < 0 or d3 < 0
    pos = d1 > 0 or d2 > 0 or d3 > 0
    return not (neg and pos)


BOX_HANDLES = ('nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w')


@dataclass
class BoxShape(Shape):
    """Rectangle or oval given by two corners (kept normalised)."""
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 0.0
    y1: float = 0.0
    fill: tuple = None

    has_fill = True

    def bounds(self):
        return (min(self.x0, self.x1), min(self.y0, self.y1),
                max(self.x0, self.x1), max(self.y0, self.y1))

    def normalise(self):
        self.x0, self.y0, self.x1, self.y1 = self.bounds()

    def handles(self):
        x0, y0, x1, y1 = self.bounds()
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        pos = {'nw': (x0, y0), 'n': (cx, y0), 'ne': (x1, y0), 'e': (x1, cy),
               'se': (x1, y1), 's': (cx, y1), 'sw': (x0, y1), 'w': (x0, cy)}
        return [(n, pos[n]) for n in BOX_HANDLES]

    def map_points(self, fn):
        ax, ay = fn(self.x0, self.y0)
        bx, by = fn(self.x1, self.y1)
        self.x0, self.y0, self.x1, self.y1 = ax, ay, bx, by
        self.normalise()

    def drag_handle(self, start, name, x, y, constrain=False):
        x0, y0, x1, y1 = start.bounds()
        if name in ('nw', 'ne', 'se', 'sw'):
            ax = x1 if 'w' in name else x0
            ay = y1 if 'n' in name else y0
            if constrain:
                x, y = constrain_square(ax, ay, x, y)
            self.x0, self.y0, self.x1, self.y1 = ax, ay, x, y
        elif name in ('n', 's'):
            ay = y1 if name == 'n' else y0
            self.x0, self.y0, self.x1, self.y1 = x0, ay, x1, y
        elif name in ('e', 'w'):
            ax = x1 if name == 'w' else x0
            self.x0, self.y0, self.x1, self.y1 = ax, y0, x, y1
        else:
            return
        self.normalise()

    def is_degenerate(self):
        x0, y0, x1, y1 = self.bounds()
        return (x1 - x0) < 2.0 and (y1 - y0) < 2.0


@dataclass
class RectShape(BoxShape):
    kind = 'rect'

    def hit(self, x, y, tol):
        x0, y0, x1, y1 = self.bounds()
        t = tol + self.width / 2
        outer = x0 - t <= x <= x1 + t and y0 - t <= y <= y1 + t
        if not outer:
            return False
        if self.fill is not None:
            return True
        inner = x0 + t < x < x1 - t and y0 + t < y < y1 - t
        return not inner


@dataclass
class OvalShape(BoxShape):
    kind = 'oval'

    def hit(self, x, y, tol):
        x0, y0, x1, y1 = self.bounds()
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
        t = tol + self.width / 2
        if rx < 1 or ry < 1:
            return dist_point_segment(x, y, x0, y0, x1, y1) <= t
        k = math.hypot((x - cx) / rx, (y - cy) / ry)
        if self.fill is not None and k <= 1:
            return True
        if k == 0:
            return min(rx, ry) <= t
        d = math.hypot(x - cx, y - cy) * abs(1 - 1 / k)
        return d <= t


def point_in_polygon(px, py, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _hit_outline(shape, x, y, tol, poly):
    t = tol + shape.width / 2
    if getattr(shape, 'fill', None) is not None and point_in_polygon(x, y, poly):
        return True
    return dist_point_polyline(x, y, list(poly) + [poly[0]]) <= t


def count_handle_x(n, lo, hi, x0, x1):
    """x of a 'count' handle (star points / polygon sides) inside [x0, x1]:
    lo maps to 15 % of the width, hi to 85 %."""
    f = (clamp(n, lo, hi) - lo) / max(1, hi - lo)
    return x0 + (x1 - x0) * (0.15 + 0.7 * f)


def count_from_x(x, lo, hi, x0, x1):
    w = max(1e-6, x1 - x0)
    f = clamp(((x - x0) / w - 0.15) / 0.7, 0.0, 1.0)
    return int(round(lo + f * (hi - lo)))


@dataclass
class RoundRectShape(RectShape):
    """Rectangle with rounded corners; the green handle sets the radius."""
    radius: float = 16.0

    kind = 'roundrect'

    def corner_radius(self):
        x0, y0, x1, y1 = self.bounds()
        return clamp(self.radius, 0.0, min(x1 - x0, y1 - y0) / 2)

    def handles(self):
        x0, y0, _x1, _y1 = self.bounds()
        return super().handles() + [('radius', (x0 + self.corner_radius(), y0))]

    def drag_handle(self, start, name, x, y, constrain=False):
        if name == 'radius':
            x0, y0, x1, y1 = start.bounds()
            self.radius = clamp(x - x0, 0.0, min(x1 - x0, y1 - y0) / 2)
            return
        super().drag_handle(start, name, x, y, constrain)


STAR_MIN, STAR_MAX = 3, 12
POLY_MIN, POLY_MAX = 3, 12
STAR_INNER = 0.45


def star_vertices(x0, y0, x1, y1, n, inner=STAR_INNER):
    """2n vertices of an n-pointed star inscribed in the box, first point up."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
    out = []
    for i in range(2 * n):
        k = 1.0 if i % 2 == 0 else inner
        a = -math.pi / 2 + i * math.pi / n
        out.append((cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)))
    return out


def polygon_vertices(x0, y0, x1, y1, n):
    """n vertices of a regular polygon inscribed in the box's ellipse, first up."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
    return [(cx + rx * math.cos(-math.pi / 2 + 2 * math.pi * i / n),
             cy + ry * math.sin(-math.pi / 2 + 2 * math.pi * i / n)) for i in range(n)]


@dataclass
class StarShape(BoxShape):
    points: int = 5

    kind = 'star'

    def vertices(self):
        return star_vertices(*self.bounds(), self.points)

    def handles(self):
        x0, y0, x1, y1 = self.bounds()
        hx = count_handle_x(self.points, STAR_MIN, STAR_MAX, x0, x1)
        return super().handles() + [('points', (hx, (y0 + y1) / 2))]

    def drag_handle(self, start, name, x, y, constrain=False):
        if name == 'points':
            x0, _y0, x1, _y1 = start.bounds()
            self.points = count_from_x(x, STAR_MIN, STAR_MAX, x0, x1)
            return
        super().drag_handle(start, name, x, y, constrain)

    def hit(self, x, y, tol):
        return _hit_outline(self, x, y, tol, self.vertices())


@dataclass
class PolygonShape(BoxShape):
    sides: int = 5

    kind = 'polygon'

    def vertices(self):
        return polygon_vertices(*self.bounds(), self.sides)

    def handles(self):
        x0, y0, x1, y1 = self.bounds()
        hx = count_handle_x(self.sides, POLY_MIN, POLY_MAX, x0, x1)
        return super().handles() + [('sides', (hx, (y0 + y1) / 2))]

    def drag_handle(self, start, name, x, y, constrain=False):
        if name == 'sides':
            x0, _y0, x1, _y1 = start.bounds()
            self.sides = count_from_x(x, POLY_MIN, POLY_MAX, x0, x1)
            return
        super().drag_handle(start, name, x, y, constrain)

    def hit(self, x, y, tol):
        return _hit_outline(self, x, y, tol, self.vertices())


def _arc_points(cx, cy, r, a0, a1, n=6):
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / n), cy + r * math.sin(a0 + (a1 - a0) * i / n))
            for i in range(n + 1)]


def bubble_outline(x0, y0, x1, y1, tx, ty):
    """Closed outline (clockwise, y down) of a speech bubble: a rounded box
    whose edge facing the tail tip (tx, ty) grows a wedge reaching the tip.
    No wedge when the tip lies inside the box."""
    w, h = x1 - x0, y1 - y0
    r = min(w, h) * 0.25
    r = clamp(r, 0.0, 24.0 if min(w, h) > 0 else 0.0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    inside = x0 <= tx <= x1 and y0 <= ty <= y1
    edge = None
    if not inside and w > 0 and h > 0:
        nx, ny = (tx - cx) / (w / 2), (ty - cy) / (h / 2)
        if abs(ny) >= abs(nx):
            edge = 's' if ny > 0 else 'n'
        else:
            edge = 'e' if nx > 0 else 'w'

    def wedge(a, b, along, length):
        """Base [lo, hi] of the wedge on an edge from a to b (coordinate `along`)."""
        straight = length - 2 * r
        half = clamp(straight * 0.18, 2.0, max(2.0, straight / 2))
        lo, hi = min(a, b) + r, max(a, b) - r
        c = clamp(along, lo + half, hi - half) if hi - lo > 2 * half else (lo + hi) / 2
        return c - half, c + half

    pts = []
    # top edge, left to right
    pts += _arc_points(x0 + r, y0 + r, r, math.pi, 1.5 * math.pi)
    if edge == 'n':
        a, b = wedge(x0, x1, tx, w)
        pts += [(a, y0), (tx, ty), (b, y0)]
    pts += _arc_points(x1 - r, y0 + r, r, 1.5 * math.pi, 2 * math.pi)
    if edge == 'e':
        a, b = wedge(y0, y1, ty, h)
        pts += [(x1, a), (tx, ty), (x1, b)]
    pts += _arc_points(x1 - r, y1 - r, r, 0, 0.5 * math.pi)
    if edge == 's':
        a, b = wedge(x0, x1, tx, w)
        pts += [(b, y1), (tx, ty), (a, y1)]
    pts += _arc_points(x0 + r, y1 - r, r, 0.5 * math.pi, math.pi)
    if edge == 'w':
        a, b = wedge(y0, y1, ty, h)
        pts += [(x0, b), (tx, ty), (x0, a)]
    return pts


@dataclass
class BubbleShape(BoxShape):
    """Speech bubble; ``tail`` is the tail tip (None = default, below-left,
    following the box). The green handle moves the tail."""
    tail: tuple = None

    kind = 'bubble'

    def tail_point(self):
        if self.tail is not None:
            return self.tail
        x0, y0, x1, y1 = self.bounds()
        return (x0 + (x1 - x0) * 0.25, y1 + max(12.0, (y1 - y0) * 0.35))

    def outline(self):
        return bubble_outline(*self.bounds(), *self.tail_point())

    def bounds(self):
        return (min(self.x0, self.x1), min(self.y0, self.y1),
                max(self.x0, self.x1), max(self.y0, self.y1))

    def full_bounds(self):
        x0, y0, x1, y1 = self.bounds()
        tx, ty = self.tail_point()
        return (min(x0, tx), min(y0, ty), max(x1, tx), max(y1, ty))

    def handles(self):
        return super().handles() + [('tail', self.tail_point())]

    def map_points(self, fn):
        if self.tail is not None:
            self.tail = tuple(fn(*self.tail))
        super().map_points(fn)

    def drag_handle(self, start, name, x, y, constrain=False):
        if name == 'tail':
            self.tail = (x, y)
            return
        super().drag_handle(start, name, x, y, constrain)

    def hit(self, x, y, tol):
        return _hit_outline(self, x, y, tol, self.outline())


SPOT_DIM = 0.55   # how dark the Highlight shape makes everything outside it


@dataclass
class SpotlightShape(BoxShape):
    """macOS "Highlight": dims everything outside a rounded box. Hit only on
    its edge so other shapes can still be drawn inside it."""
    kind = 'spotlight'
    has_fill = False

    def corner_radius(self):
        x0, y0, x1, y1 = self.bounds()
        return min(12.0, (x1 - x0) / 2, (y1 - y0) / 2)

    def hit(self, x, y, tol):
        x0, y0, x1, y1 = self.bounds()
        t = tol + 2
        outer = x0 - t <= x <= x1 + t and y0 - t <= y <= y1 + t
        inner = x0 + t < x < x1 - t and y0 + t < y < y1 - t
        return outer and not inner


LOUPE_MAG_MIN, LOUPE_MAG_MAX = 1.25, 8.0
LOUPE_SIZE_ANGLE = math.pi / 4          # size handle: bottom-right on the ring


def loupe_mag_angle(mag):
    """Angle (y down) of the magnification handle: the upper half of the ring,
    from 9 o'clock (min) over 12 to 3 o'clock (max)."""
    f = (clamp(mag, LOUPE_MAG_MIN, LOUPE_MAG_MAX) - LOUPE_MAG_MIN) / (LOUPE_MAG_MAX - LOUPE_MAG_MIN)
    return -math.pi + f * math.pi


def loupe_mag_from_angle(angle):
    a = math.atan2(math.sin(angle), math.cos(angle))     # -pi..pi
    if a > 0:            # lower half: snap to the nearer end
        a = 0.0 if a < math.pi / 2 else -math.pi
    f = (a + math.pi) / math.pi
    return round(LOUPE_MAG_MIN + f * (LOUPE_MAG_MAX - LOUPE_MAG_MIN), 2)


@dataclass
class LoupeShape(Shape):
    """Circular magnifier over (cx, cy) with radius r and magnification mag."""
    cx: float = 0.0
    cy: float = 0.0
    r: float = 0.0
    mag: float = 2.0

    kind = 'loupe'

    def bounds(self):
        return (self.cx - self.r, self.cy - self.r, self.cx + self.r, self.cy + self.r)

    def handles(self):
        a = loupe_mag_angle(self.mag)
        return [('size', (self.cx + self.r * math.cos(LOUPE_SIZE_ANGLE),
                          self.cy + self.r * math.sin(LOUPE_SIZE_ANGLE))),
                ('mag', (self.cx + self.r * math.cos(a), self.cy + self.r * math.sin(a)))]

    def hit(self, x, y, tol):
        return dist(x, y, self.cx, self.cy) <= self.r + tol + self.width / 2

    def map_points(self, fn):
        self.cx, self.cy = fn(self.cx, self.cy)

    def drag_handle(self, start, name, x, y, constrain=False):
        if name == 'size':
            self.r = max(4.0, dist(x, y, start.cx, start.cy))
        elif name == 'mag':
            self.mag = loupe_mag_from_angle(math.atan2(y - start.cy, x - start.cx))

    def is_degenerate(self):
        return self.r < 4.0


@dataclass
class TextShape(Shape):
    """A text box; (x, y) is its top-left. Extents are measured by the
    renderer (``ext_w``/``ext_h``) and estimated until then."""
    x: float = 0.0
    y: float = 0.0
    text: str = ''
    size: float = 24.0
    fill: tuple = None
    font: str = 'Sans'
    bold: bool = True
    italic: bool = False
    underline: bool = False
    align: str = 'left'          # 'left' | 'center' | 'right'
    box_w: float = 0.0           # > 0: fixed box width, text wraps (resizable box)
    ext_w: float = field(default=0.0, compare=False)
    ext_h: float = field(default=0.0, compare=False)

    kind = 'text'
    has_fill = True
    PAD = 0.25   # background padding, fraction of size
    MIN_BOX = 1.0  # minimum box width, in units of size

    def extents(self):
        if self.ext_w > 0 and self.ext_h > 0:
            return self.ext_w, self.ext_h
        lines = (self.text or ' ').split('\n')
        w = max(len(line) for line in lines) * self.size * 0.6 or self.size * 0.6
        if self.box_w > 0:
            n = sum(max(1, math.ceil(len(line) * self.size * 0.6 / self.box_w)) for line in lines)
            return self.box_w, n * self.size * 1.25
        return w, len(lines) * self.size * 1.25

    def handles(self):
        x0, y0, x1, y1 = self.bounds()
        return [('e', (x1, (y0 + y1) / 2))]

    def drag_handle(self, start, name, x, y, constrain=False):
        if name == 'e':
            pad = start.size * start.PAD
            self.box_w = max(start.size * self.MIN_BOX, x - pad - start.x)
            self.ext_w = self.ext_h = 0.0

    def bounds(self):
        w, h = self.extents()
        pad = self.size * self.PAD
        return (self.x - pad, self.y - pad, self.x + w + pad, self.y + h + pad)

    def hit(self, x, y, tol):
        x0, y0, x1, y1 = self.bounds()
        return x0 - tol <= x <= x1 + tol and y0 - tol <= y <= y1 + tol

    def map_points(self, fn):
        # Map the centre so the text stays in place visually (glyphs stay upright).
        w, h = self.extents()
        cx, cy = fn(self.x + w / 2, self.y + h / 2)
        self.x, self.y = cx - w / 2, cy - h / 2


@dataclass
class HighlighterShape(Shape):
    """Freehand translucent stroke; ``width`` is the actual pen width."""
    points: list = field(default_factory=list)

    kind = 'highlighter'

    def bounds(self):
        xs = [p[0] for p in self.points] or [0]
        ys = [p[1] for p in self.points] or [0]
        return (min(xs), min(ys), max(xs), max(ys))

    def hit(self, x, y, tol):
        return dist_point_polyline(x, y, self.points) <= tol + self.width / 2

    def map_points(self, fn):
        self.points = [tuple(fn(px, py)) for px, py in self.points]

    def is_degenerate(self):
        return not self.points


@dataclass
class FreehandShape(Shape):
    """Draw / Sketch stroke. ``pressures`` (0..1 per point) when a stylus
    gave pressure, else None (constant width)."""
    points: list = field(default_factory=list)
    pressures: list = None

    kind = 'draw'

    def bounds(self):
        xs = [p[0] for p in self.points] or [0]
        ys = [p[1] for p in self.points] or [0]
        return (min(xs), min(ys), max(xs), max(ys))

    def hit(self, x, y, tol):
        return dist_point_polyline(x, y, self.points) <= tol + self.width / 2

    def map_points(self, fn):
        self.points = [tuple(fn(px, py)) for px, py in self.points]

    def is_degenerate(self):
        return len(self.points) < 2

    def width_at(self, i):
        """Pen width at point i: pressure scales it between 30 % and 130 %."""
        if not self.pressures or i >= len(self.pressures):
            return self.width
        return self.width * (0.3 + clamp(self.pressures[i], 0.0, 1.0))


def smooth_points(pts, iterations=2):
    """Chaikin corner cutting (keeps both ends), for a smooth freehand line."""
    pts = [tuple(p) for p in pts]
    for _ in range(iterations):
        if len(pts) < 3:
            return pts
        out = [pts[0]]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            out.append((0.75 * ax + 0.25 * bx, 0.75 * ay + 0.25 * by))
            out.append((0.25 * ax + 0.75 * bx, 0.25 * ay + 0.75 * by))
        out.append(pts[-1])
        pts = out
    return pts


CLOSED_SHAPES = ('rect', 'roundrect', 'oval', 'star', 'polygon', 'bubble')
SHAPE_TOOLS = ('arrow', 'line', 'rect', 'oval', 'text', 'highlighter',
               'roundrect', 'bubble', 'star', 'polygon', 'spotlight', 'loupe',
               'sketch', 'draw')


# ---------------------------------------------------------------------------
# Document + undo
# ---------------------------------------------------------------------------

@dataclass
class State:
    rotation: int = 0
    crop: Rect = None
    shapes: list = field(default_factory=list)


class Document:
    def __init__(self, width, height):
        if width < 1 or height < 1:
            raise ValueError('image must be at least 1x1')
        self.base_w = int(width)
        self.base_h = int(height)
        self.rotation = 0          # quarter turns clockwise, 0..3
        self.crop = None           # Rect in the rotated full-image frame, or None
        self.shapes = []

    @property
    def size(self):
        """Size of the rotated full image (before crop)."""
        if self.rotation % 2:
            return self.base_h, self.base_w
        return self.base_w, self.base_h

    @property
    def output_rect(self):
        if self.crop is not None:
            return Rect(*self.crop.as_tuple())
        w, h = self.size
        return Rect(0, 0, w, h)

    def snapshot(self):
        return State(self.rotation, copy.deepcopy(self.crop), copy.deepcopy(self.shapes))

    def restore(self, state):
        self.rotation = state.rotation
        self.crop = copy.deepcopy(state.crop)
        self.shapes = copy.deepcopy(state.shapes)

    def rotate(self, cw=True):
        w, h = self.size
        fn = lambda x, y: rotate_point(x, y, w, h, cw)  # noqa: E731
        for s in self.shapes:
            s.map_points(fn)
        if self.crop is not None:
            self.crop = rotate_rect(self.crop, w, h, cw)
        self.rotation = (self.rotation + (1 if cw else -1)) % 4

    def set_crop(self, rect):
        w, h = self.size
        if rect is None or (rect.x == 0 and rect.y == 0 and rect.w == w and rect.h == h):
            self.crop = None
        else:
            self.crop = Rect(*rect.as_tuple())

    def hit_test(self, x, y, tol):
        """Index of the topmost shape at (x, y) or None."""
        for i in range(len(self.shapes) - 1, -1, -1):
            if self.shapes[i].hit(x, y, tol):
                return i
        return None


class History:
    """Unlimited undo / redo of Document States."""

    def __init__(self):
        self.undo_stack = []
        self.redo_stack = []

    def push(self, state):
        self.undo_stack.append(state)
        self.redo_stack.clear()

    @property
    def can_undo(self):
        return bool(self.undo_stack)

    @property
    def can_redo(self):
        return bool(self.redo_stack)

    def undo(self, current):
        if not self.undo_stack:
            return None
        self.redo_stack.append(current)
        return self.undo_stack.pop()

    def redo(self, current):
        if not self.redo_stack:
            return None
        self.undo_stack.append(current)
        return self.redo_stack.pop()


# ---------------------------------------------------------------------------
# Crop
# ---------------------------------------------------------------------------

CROP_HANDLES = ('nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w')


class CropSession:
    """Interactive crop frame over a W x H (rotated) image, in integer pixels."""

    def __init__(self, img_w, img_h, rect=None):
        self.W = int(img_w)
        self.H = int(img_h)
        if rect is None:
            rect = Rect(0, 0, self.W, self.H)
        self.rect = self._clamp_rect(Rect(*rect.as_tuple()))
        self._handle = None
        self._start_rect = None
        self._start_pt = None

    # -- geometry ----------------------------------------------------------
    def _clamp_rect(self, r):
        w = int(clamp(round(r.w), 1, self.W))
        h = int(clamp(round(r.h), 1, self.H))
        x = int(clamp(round(r.x), 0, self.W - w))
        y = int(clamp(round(r.y), 0, self.H - h))
        return Rect(x, y, w, h)

    def handle_positions(self):
        r = self.rect
        cx, cy = r.x + r.w / 2, r.y + r.h / 2
        pos = {'nw': (r.x, r.y), 'n': (cx, r.y), 'ne': (r.right, r.y),
               'e': (r.right, cy), 'se': (r.right, r.bottom), 's': (cx, r.bottom),
               'sw': (r.x, r.bottom), 'w': (r.x, cy)}
        return [(n, pos[n]) for n in CROP_HANDLES]

    def handle_at(self, x, y, tol):
        """'nw'..'w' for a handle / edge, 'move' inside, None outside."""
        r = self.rect
        best, best_d = None, math.inf
        for name in ('nw', 'ne', 'se', 'sw'):
            hx, hy = dict(self.handle_positions())[name]
            d = dist(x, y, hx, hy)
            if d <= tol * 1.5 and d < best_d:
                best, best_d = name, d
        if best:
            return best
        in_x = r.x - tol <= x <= r.right + tol
        in_y = r.y - tol <= y <= r.bottom + tol
        edges = []
        if in_y:
            edges.append((abs(x - r.x), 'w'))
            edges.append((abs(x - r.right), 'e'))
        if in_x:
            edges.append((abs(y - r.y), 'n'))
            edges.append((abs(y - r.bottom), 's'))
        edges = [e for e in edges if e[0] <= tol]
        if edges:
            return min(edges)[1]
        if r.contains(x, y):
            return 'move'
        return None

    # -- dragging ----------------------------------------------------------
    def begin(self, handle, x, y):
        self._handle = handle
        self._start_rect = Rect(*self.rect.as_tuple())
        self._start_pt = (x, y)

    @property
    def dragging(self):
        return self._handle is not None

    def end(self):
        self._handle = None

    def _snap(self, v, limit, snap):
        if snap > 0:
            if abs(v) <= snap:
                return 0
            if abs(limit - v) <= snap:
                return limit
        return v

    def update(self, x, y, keep_aspect=False, snap=0.0):
        h = self._handle
        if h is None:
            return
        s = self._start_rect
        dx, dy = x - self._start_pt[0], y - self._start_pt[1]
        if h == 'move':
            nx = clamp(s.x + dx, 0, self.W - s.w)
            ny = clamp(s.y + dy, 0, self.H - s.h)
            if snap > 0:
                if nx <= snap:
                    nx = 0
                elif self.W - (nx + s.w) <= snap:
                    nx = self.W - s.w
                if ny <= snap:
                    ny = 0
                elif self.H - (ny + s.h) <= snap:
                    ny = self.H - s.h
            self.rect = self._clamp_rect(Rect(nx, ny, s.w, s.h))
            return

        left, top, right, bottom = s.x, s.y, s.right, s.bottom
        # pointer position of the dragged edges, snapped and clamped
        px = clamp(self._snap((s.x if 'w' in h else s.right) + dx, self.W, snap), 0, self.W)
        py = clamp(self._snap((s.y if 'n' in h else s.bottom) + dy, self.H, snap), 0, self.H)

        if keep_aspect and len(h) == 2 and s.w > 0 and s.h > 0:
            sx = -1 if 'w' in h else 1
            sy = -1 if 'n' in h else 1
            ax = right if sx < 0 else left
            ay = bottom if sy < 0 else top
            a = s.w / s.h
            w = max(1.0, sx * (px - ax))
            hh = max(1.0, sy * (py - ay))
            if w / hh > a:
                hh = w / a
            else:
                w = hh * a
            maxw = (self.W - ax) if sx > 0 else ax
            maxh = (self.H - ay) if sy > 0 else ay
            if w > maxw:
                w, hh = maxw, maxw / a
            if hh > maxh:
                hh, w = maxh, maxh * a
            w, hh = max(1.0, w), max(1.0, hh)
            nx = ax if sx > 0 else ax - w
            ny = ay if sy > 0 else ay - hh
            # round edges, not sizes, so the anchor stays exact
            x0, y0 = round(nx), round(ny)
            x1, y1 = round(nx + w), round(ny + hh)
            if x1 - x0 < 1:
                x1 = x0 + 1
            if y1 - y0 < 1:
                y1 = y0 + 1
            self.rect = self._clamp_rect(Rect(x0, y0, x1 - x0, y1 - y0))
            return

        if 'w' in h:
            left = min(round(px), right - 1)
        if 'e' in h:
            right = max(round(px), left + 1)
        if 'n' in h:
            top = min(round(py), bottom - 1)
        if 's' in h:
            bottom = max(round(py), top + 1)
        self.rect = self._clamp_rect(Rect(left, top, right - left, bottom - top))

    def rotate(self, cw=True):
        rotated = rotate_rect(self.rect, self.W, self.H, cw)
        self.W, self.H = self.H, self.W
        self.rect = self._clamp_rect(rotated)
        self._handle = None


# ---------------------------------------------------------------------------
# View transform (image px <-> widget px)
# ---------------------------------------------------------------------------

@dataclass
class ViewTransform:
    scale: float
    ox: float          # widget position of the visible rect's origin
    oy: float
    src_x: float       # image position of the visible rect's origin
    src_y: float

    def to_widget(self, x, y):
        return (self.ox + (x - self.src_x) * self.scale,
                self.oy + (y - self.src_y) * self.scale)

    def to_image(self, wx, wy):
        return (self.src_x + (wx - self.ox) / self.scale,
                self.src_y + (wy - self.oy) / self.scale)


def fit_transform(visible, avail_w, avail_h, margin=24, max_scale=1.0):
    """Fit `visible` (a Rect in image px) centred inside avail_w x avail_h."""
    aw = max(1.0, avail_w - 2 * margin)
    ah = max(1.0, avail_h - 2 * margin)
    scale = min(aw / max(1, visible.w), ah / max(1, visible.h))
    if max_scale:
        scale = min(scale, max_scale)
    scale = max(scale, 1e-4)
    ox = (avail_w - visible.w * scale) / 2
    oy = (avail_h - visible.h * scale) / 2
    return ViewTransform(scale, ox, oy, visible.x, visible.y)
