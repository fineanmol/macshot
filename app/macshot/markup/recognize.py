"""Sketch recognition: turn a freehand stroke into a clean shape (PLAN §1.6).

Pure geometry, no gi imports. ``recognize(points)`` returns one of

    ('line',    (x1, y1, x2, y2))
    ('arrow',   (x1, y1, x2, y2))          # head at (x2, y2)
    ('rect',    (x0, y0, x1, y1))
    ('oval',    (x0, y0, x1, y1))
    ('star',    (x0, y0, x1, y1), points)
    ('polygon', (x0, y0, x1, y1), sides)

or None when the stroke doesn't look like any of them (the Sketch tool then
keeps the original drawing).

Heuristics, in order:
- open strokes: straight enough -> line; a long first segment followed by a
  short "barb" scribble near its end -> arrow;
- closed strokes, after Douglas-Peucker simplification: alternating
  convex / concave corners -> star; points close to the bbox ellipse -> oval;
  four corners filling the bbox -> rectangle; 3..8 convex corners -> polygon.
"""

import math


def _dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def path_length(pts):
    return sum(_dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def resample(pts, n):
    """``n`` points evenly spaced along the polyline (the $1 recogniser step)."""
    pts = [tuple(p) for p in pts]
    if len(pts) < 2:
        return pts * n if pts else []
    total = path_length(pts)
    if total == 0:
        return [pts[0]] * n
    step = total / (n - 1)
    out = [pts[0]]
    acc = 0.0
    prev = pts[0]
    i = 1
    while i < len(pts):
        cur = pts[i]
        d = _dist(prev, cur)
        if d > 0 and acc + d >= step:
            t = (step - acc) / d
            q = (prev[0] + t * (cur[0] - prev[0]), prev[1] + t * (cur[1] - prev[1]))
            out.append(q)
            prev = q
            acc = 0.0
        else:
            acc += d
            prev = cur
            i += 1
    while len(out) < n:
        out.append(pts[-1])
    return out[:n]


def _seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 == 0:
        return _dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return _dist(p, (a[0] + t * dx, a[1] + t * dy))


def simplify(pts, eps):
    """Douglas-Peucker simplification of an open polyline."""
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        best, idx = -1.0, None
        for i in range(a + 1, b):
            d = _seg_dist(pts[i], pts[a], pts[b])
            if d > best:
                best, idx = d, i
        if idx is not None and best > eps:
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))
    return [p for p, k in zip(pts, keep) if k]


def polygon_area(pts):
    """Signed shoelace area (positive = clockwise in y-down screen space)."""
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return a / 2


def closed_corners(pts, eps):
    """Corner points of a closed stroke: DP-simplify starting at the point
    farthest from the start, so a corner isn't lost at the seam."""
    pts = list(pts)
    if _dist(pts[0], pts[-1]) < 1e-9:
        pts = pts[:-1]
    if len(pts) < 3:
        return pts
    far = max(range(len(pts)), key=lambda i: _dist(pts[0], pts[i]))
    a = simplify(pts[:far + 1], eps)
    b = simplify(pts[far:] + [pts[0]], eps)
    ring = a[:-1] + b[:-1]
    # drop corners that are nearly collinear with their neighbours (including the seam)
    changed = True
    while changed and len(ring) > 3:
        changed = False
        for i in range(len(ring)):
            p, q, r = ring[i - 1], ring[i], ring[(i + 1) % len(ring)]
            if _seg_dist(q, p, r) < eps:
                del ring[i]
                changed = True
                break
    # merge corners that are very close to each other
    merged = []
    for p in ring:
        if merged and _dist(merged[-1], p) < eps:
            continue
        merged.append(p)
    if len(merged) > 3 and _dist(merged[0], merged[-1]) < eps:
        merged.pop()
    return merged


def _turns(ring):
    """Cross product sign of each corner (orientation-relative)."""
    n = len(ring)
    out = []
    for i in range(n):
        p, q, r = ring[i - 1], ring[i], ring[(i + 1) % n]
        out.append((q[0] - p[0]) * (r[1] - q[1]) - (q[1] - p[1]) * (r[0] - q[0]))
    return out


def ellipse_error(pts, box):
    """Mean |normalised radius - 1| of the points against the bbox ellipse."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = max(1e-6, (x1 - x0) / 2), max(1e-6, (y1 - y0) / 2)
    errs = [abs(math.hypot((x - cx) / rx, (y - cy) / ry) - 1) for x, y in pts]
    return sum(errs) / len(errs)


MIN_SIZE = 8.0          # px: anything smaller is a dot, not a shape


def recognize(points):
    pts = [tuple(p) for p in points]
    if len(pts) < 2:
        return None
    total = path_length(pts)
    box = bbox(pts)
    w, h = box[2] - box[0], box[3] - box[1]
    diag = math.hypot(w, h)
    if total < MIN_SIZE or diag < MIN_SIZE:
        return None
    rs = resample(pts, 64)
    gap = _dist(pts[0], pts[-1])

    closed = gap < max(0.2 * diag, 0.08 * total) and total > 1.6 * diag
    if not closed:
        return _recognize_open(pts, rs, total)
    return _recognize_closed(rs, box, diag)


def _recognize_open(pts, rs, total):
    a, b = rs[0], rs[-1]
    chord = _dist(a, b)
    dev = max(_seg_dist(p, a, b) for p in pts)
    if chord >= 0.92 * total or (chord > 0.6 * total and dev <= max(4.0, 0.06 * chord)):
        return ('line', (a[0], a[1], b[0], b[1]))
    # arrow: shaft = longest leg of the simplified stroke, starting at the
    # stroke's start; everything after it is a scribble near the shaft's end.
    simp = simplify(rs, max(3.0, 0.04 * total))
    if len(simp) >= 3:
        shaft_end = simp[1]
        shaft = _dist(simp[0], shaft_end)
        if shaft >= 0.5 * total:
            rest = simp[1:]
            near = all(_dist(p, shaft_end) <= 0.45 * shaft for p in rest)
            if near and path_length(rest) >= 0.12 * shaft:
                # the stroke between shaft start and end must itself be straight
                i_end = min(range(len(rs)), key=lambda i: _dist(rs[i], shaft_end))
                leg = path_length(rs[:i_end + 1])
                if leg <= 1.12 * shaft:
                    return ('arrow', (simp[0][0], simp[0][1], shaft_end[0], shaft_end[1]))
    return None


def _recognize_closed(rs, box, diag):
    ring = closed_corners(rs, max(2.0, 0.06 * diag))
    n = len(ring)
    turns = _turns(ring) if n >= 3 else []
    area = abs(polygon_area(rs))
    w, h = box[2] - box[0], box[3] - box[1]
    fill = area / max(1e-6, w * h)

    if n >= 6 and turns:
        orient = 1 if polygon_area(ring) > 0 else -1
        convex = [t * orient > 0 for t in turns]
        alternating = all(convex[i] != convex[(i + 1) % n] for i in range(n))
        if alternating and fill < 0.62:
            return ('star', box, n // 2)

    if ellipse_error(rs, box) < 0.07 and fill > 0.68:
        return ('oval', box)

    if n == 4 and fill > 0.8:
        return ('rect', box)

    if 3 <= n <= 8 and turns:
        orient = 1 if polygon_area(ring) > 0 else -1
        if all(t * orient > 0 for t in turns):
            if n == 4 and fill > 0.8:
                return ('rect', box)
            return ('polygon', box, n)
    if ellipse_error(rs, box) < 0.11 and fill > 0.68:
        return ('oval', box)
    return None
