"""Cairo rendering of a Markup document (pycairo only, no Gtk).

Used both for the on-screen canvas and for the full-resolution output on
Done, so what you see is what gets written. Text uses PangoCairo when the
PyGObject cairo bridge (python3-gi-cairo) is installed, otherwise cairo's
own text API; the same path is used on screen and in the output.
"""

import io
import math
import os
import tempfile

import cairo
import gi

try:
    gi.require_foreign('cairo')
    gi.require_version('Pango', '1.0')
    gi.require_version('PangoCairo', '1.0')
    from gi.repository import Pango, PangoCairo  # noqa: E402
    HAVE_PANGO = True
except (ImportError, ValueError):
    HAVE_PANGO = False

from .model import (HIGHLIGHT_ALPHA, SPOT_DIM, BubbleShape, FreehandShape,  # noqa: E402
                    HighlighterShape, LineShape, LoupeShape, OvalShape, PolygonShape,
                    RectShape, RoundRectShape, SpotlightShape, StarShape, TextShape,
                    smooth_points)

TEXT_FONT = 'Sans Bold'
_ALIGN_F = {'left': 0.0, 'center': 0.5, 'right': 1.0}


# ---------------------------------------------------------------- loading
def load_surface(path):
    """Load an image file as a cairo ImageSurface (ARGB32)."""
    try:
        return cairo.ImageSurface.create_from_png(path)
    except Exception:
        pass
    gi.require_version('GdkPixbuf', '2.0')
    from gi.repository import GdkPixbuf
    pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
    ok, data = pixbuf.save_to_bufferv('png', [], [])
    if not ok:
        raise IOError('cannot convert %s to PNG' % path)
    return cairo.ImageSurface.create_from_png(io.BytesIO(data))


# ---------------------------------------------------------------- drawing
def apply_rotation(cr, base_w, base_h, rotation):
    """Map base-image pixels to the rotated frame (quarter turns clockwise)."""
    r = rotation % 4
    if r == 1:
        cr.translate(base_h, 0)
        cr.rotate(math.pi / 2)
    elif r == 2:
        cr.translate(base_w, base_h)
        cr.rotate(math.pi)
    elif r == 3:
        cr.translate(0, base_w)
        cr.rotate(-math.pi / 2)


def draw_base(cr, doc, surface, filt=cairo.FILTER_GOOD):
    cr.save()
    apply_rotation(cr, doc.base_w, doc.base_h, doc.rotation)
    cr.set_source_surface(surface, 0, 0)
    cr.get_source().set_filter(filt)
    cr.rectangle(0, 0, doc.base_w, doc.base_h)
    cr.fill()
    cr.restore()


def _set_rgba(cr, c, alpha_mul=1.0):
    cr.set_source_rgba(c[0], c[1], c[2], (c[3] if len(c) > 3 else 1.0) * alpha_mul)


def _font_options():
    # unhinted metrics so the on-screen (scaled) layout matches the output
    fo = cairo.FontOptions()
    fo.set_hint_metrics(cairo.HINT_METRICS_OFF)
    fo.set_hint_style(cairo.HINT_STYLE_NONE)
    return fo


# ---------------------------------------------------------------- text
def text_layout(cr, shape):
    layout = PangoCairo.create_layout(cr)
    PangoCairo.context_set_font_options(layout.get_context(), _font_options())
    layout.context_changed()
    desc = Pango.FontDescription.from_string(shape.font or 'Sans')
    desc.set_weight(Pango.Weight.BOLD if shape.bold else Pango.Weight.NORMAL)
    desc.set_style(Pango.Style.ITALIC if shape.italic else Pango.Style.NORMAL)
    desc.set_absolute_size(max(1.0, shape.size) * Pango.SCALE)
    layout.set_font_description(desc)
    if shape.box_w > 0:
        layout.set_width(int(shape.box_w * Pango.SCALE))
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    layout.set_alignment({'center': Pango.Alignment.CENTER,
                          'right': Pango.Alignment.RIGHT}.get(shape.align, Pango.Alignment.LEFT))
    if shape.underline:
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_underline_new(Pango.Underline.SINGLE))
        layout.set_attributes(attrs)
    layout.set_text(shape.text or ' ', -1)
    return layout


def _toy_font(cr, shape):
    cr.select_font_face(shape.font or 'Sans',
                        cairo.FONT_SLANT_ITALIC if shape.italic else cairo.FONT_SLANT_NORMAL,
                        cairo.FONT_WEIGHT_BOLD if shape.bold else cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_options(_font_options())
    cr.set_font_size(max(1.0, shape.size))
    ascent, descent, height = cr.font_extents()[:3]
    return ascent, max(height, ascent + descent)


def wrap_text(text, width, measure):
    """Greedy word wrap of ``text`` (keeps explicit newlines) to ``width`` using
    ``measure(str) -> advance``. Words longer than a line are broken."""
    out = []
    for para in (text or '').split('\n'):
        if width <= 0:
            out.append(para)
            continue
        line = ''
        for word in para.split(' '):
            cand = word if not line else line + ' ' + word
            if measure(cand) <= width or not line and measure(word) <= width:
                line = cand
                continue
            if line:
                out.append(line)
            line = ''
            while word and measure(word) > width:
                k = len(word)
                while k > 1 and measure(word[:k]) > width:
                    k -= 1
                out.append(word[:k])
                word = word[k:]
            line = word
        out.append(line)
    return out or ['']


def _toy_lines(cr, shape):
    """[(line, advance)] after wrapping, in the shape's font (already set)."""
    adv = lambda t: cr.text_extents(t).x_advance if t else 0.0  # noqa: E731
    lines = wrap_text(shape.text or '', shape.box_w, adv)
    return [(ln, adv(ln)) for ln in lines]


def measure_text(cr, shape):
    """Update the shape's cached extents (ext_w, ext_h) and return them."""
    if HAVE_PANGO:
        layout = text_layout(cr, shape)
        _ink, logical = layout.get_pixel_extents()
        w = shape.box_w if shape.box_w > 0 else float(logical.width)
        shape.ext_w = max(1.0, float(w))
        shape.ext_h = max(1.0, float(logical.height))
        return shape.ext_w, shape.ext_h
    cr.save()
    _ascent, line_h = _toy_font(cr, shape)
    lines = _toy_lines(cr, shape)
    width = max(a for _l, a in lines) if lines else 0.0
    if not (shape.text or '').strip():
        width = max(width, cr.text_extents(' ').x_advance)
    cr.restore()
    shape.ext_w = max(1.0, float(shape.box_w if shape.box_w > 0 else width))
    shape.ext_h = max(1.0, float(line_h * len(lines)))
    return shape.ext_w, shape.ext_h


def draw_text(cr, shape, show_caret=False):
    """Draw the glyphs (current source colour) and optionally a caret."""
    caret = None
    if HAVE_PANGO:
        layout = text_layout(cr, shape)
        cr.move_to(shape.x, shape.y)
        PangoCairo.show_layout(cr, layout)
        if show_caret:
            strong, _weak = layout.get_cursor_pos(len((shape.text or '').encode('utf-8')))
            caret = (shape.x + strong.x / Pango.SCALE, shape.y + strong.y / Pango.SCALE,
                     strong.height / Pango.SCALE)
    else:
        ascent, line_h = _toy_font(cr, shape)
        lines = _toy_lines(cr, shape)
        box = shape.box_w if shape.box_w > 0 else max(a for _l, a in lines)
        f = _ALIGN_F.get(shape.align, 0.0)
        thick = max(1.0, shape.size / 16)
        for i, (line, adv) in enumerate(lines):
            lx = shape.x + (box - adv) * f
            base = shape.y + ascent + i * line_h
            cr.move_to(lx, base)
            cr.show_text(line)
            cr.new_path()
            if shape.underline and adv > 0:
                cr.rectangle(lx, base + shape.size * 0.1, adv, thick)
                cr.fill()
        cr.new_path()
        if show_caret:
            last, adv = lines[-1] if lines else ('', 0.0)
            lx = shape.x + (box - adv) * f
            caret = (lx + adv, shape.y + (len(lines) - 1) * line_h, line_h)
    if caret is not None:
        cx, cy, ch = caret
        cr.set_line_width(max(1.0, shape.size / 16))
        cr.move_to(cx + 1, cy)
        cr.line_to(cx + 1, cy + ch)
        cr.stroke()


# ---------------------------------------------------------------- shapes
def _rounded_rect(cr, x, y, w, h, r):
    r = max(0.0, min(r, w / 2, h / 2))
    if r <= 0:
        cr.rectangle(x, y, w, h)
        return
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _poly(cr, pts):
    cr.move_to(*pts[0])
    for p in pts[1:]:
        cr.line_to(*p)
    cr.close_path()


def closed_path(cr, s):
    """Outline path of a closed (box-like) shape."""
    x0, y0, x1, y1 = s.bounds()
    w, h = x1 - x0, y1 - y0
    if isinstance(s, RoundRectShape):
        _rounded_rect(cr, x0, y0, w, h, s.corner_radius())
    elif isinstance(s, RectShape):
        cr.rectangle(x0, y0, w, h)
    elif isinstance(s, OvalShape):
        if w > 0 and h > 0:
            cr.save()
            cr.translate(x0 + w / 2, y0 + h / 2)
            cr.scale(w / 2, h / 2)
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.restore()
        else:
            cr.move_to(x0, y0)
            cr.line_to(x1, y1)
    elif isinstance(s, (StarShape, PolygonShape)):
        _poly(cr, s.vertices())
    elif isinstance(s, BubbleShape):
        _poly(cr, s.outline())


def _dash(cr, s):
    if s.dash:
        w = max(1.0, s.width)
        cr.set_dash([w * 2.5, w * 2.0])


def _freehand(cr, s):
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    _set_rgba(cr, s.stroke)
    _dash(cr, s)
    pts = s.points
    if not pts:
        return
    if s.pressures:
        pattern = cr.get_dash()[0]
        walked = 0.0
        for i in range(len(pts) - 1):
            if pattern:
                # each segment is its own stroke: carry the dash phase over
                cr.set_dash(pattern, walked)
            cr.set_line_width((s.width_at(i) + s.width_at(i + 1)) / 2)
            cr.move_to(*pts[i])
            cr.line_to(*pts[i + 1])
            cr.stroke()
            walked += math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        return
    cr.set_line_width(s.width)
    sm = smooth_points(pts)
    cr.move_to(*sm[0])
    if len(sm) == 1:
        cr.line_to(sm[0][0] + 0.01, sm[0][1])
    for p in sm[1:]:
        cr.line_to(*p)
    cr.stroke()


def _loupe(cr, s, below):
    cr.save()
    cr.arc(s.cx, s.cy, max(0.0, s.r), 0, 2 * math.pi)
    cr.clip()
    cr.set_source_rgb(1, 1, 1)
    cr.paint()
    if below is not None:
        cr.translate(s.cx, s.cy)
        cr.scale(s.mag, s.mag)
        cr.translate(-s.cx, -s.cy)
        below(cr)
    cr.restore()
    cr.new_path()
    cr.arc(s.cx, s.cy, max(0.0, s.r), 0, 2 * math.pi)
    cr.set_line_width(max(1.0, s.width))
    _set_rgba(cr, s.stroke)
    _dash(cr, s)
    cr.stroke()


def _spotlight(cr, s):
    x0, y0, x1, y1 = s.bounds()
    big = 1e5
    cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    cr.rectangle(-big, -big, 2 * big, 2 * big)
    _rounded_rect(cr, x0, y0, x1 - x0, y1 - y0, s.corner_radius())
    cr.set_source_rgba(0, 0, 0, SPOT_DIM)
    cr.fill()


def _shape_body(cr, s, show_caret=False, below=None):
    cr.new_path()
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    if isinstance(s, LineShape):
        cr.set_line_width(s.width)
        _set_rgba(cr, s.stroke)
        heads = s.heads()
        cr.set_line_cap(cairo.LINE_CAP_BUTT if heads else cairo.LINE_CAP_ROUND)
        _dash(cr, s)
        (x0, y0), c, (x3, y3) = s.shaft()
        cr.move_to(x0, y0)
        if c is None:
            cr.line_to(x3, y3)
        else:
            # quadratic -> cubic Bezier
            cr.curve_to(x0 + 2 / 3 * (c[0] - x0), y0 + 2 / 3 * (c[1] - y0),
                        x3 + 2 / 3 * (c[0] - x3), y3 + 2 / 3 * (c[1] - y3), x3, y3)
        cr.stroke()
        cr.set_dash([])
        for tip, left, right, _base in heads:
            cr.move_to(*tip)
            cr.line_to(*left)
            cr.line_to(*right)
            cr.close_path()
            cr.fill()
    elif isinstance(s, SpotlightShape):
        _spotlight(cr, s)
    elif isinstance(s, (RectShape, OvalShape, StarShape, PolygonShape, BubbleShape)):
        closed_path(cr, s)
        if s.fill is not None:
            _set_rgba(cr, s.fill)
            cr.fill_preserve()
        cr.set_line_width(s.width)
        _set_rgba(cr, s.stroke)
        _dash(cr, s)
        cr.stroke()
    elif isinstance(s, LoupeShape):
        _loupe(cr, s, below)
    elif isinstance(s, TextShape):
        measure_text(cr, s)
        if s.fill is not None:
            pad = s.size * s.PAD
            _rounded_rect(cr, s.x - pad, s.y - pad, s.ext_w + 2 * pad, s.ext_h + 2 * pad,
                          s.size * 0.2)
            _set_rgba(cr, s.fill)
            cr.fill()
        _set_rgba(cr, s.stroke)
        draw_text(cr, s, show_caret)
    elif isinstance(s, FreehandShape):
        _freehand(cr, s)
    elif isinstance(s, HighlighterShape):
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_width(s.width)
        _set_rgba(cr, s.stroke, HIGHLIGHT_ALPHA)
        pts = s.points
        if pts:
            cr.move_to(*pts[0])
            if len(pts) == 1:
                cr.line_to(pts[0][0] + 0.01, pts[0][1])
            for p in pts[1:]:
                cr.line_to(*p)
            cr.stroke()


def shadow_offset(s):
    return max(2.0, s.width * 0.6)


def draw_shape(cr, s, show_caret=False, below=None):
    """Draw one shape. ``below(cr)`` draws what lies under it (the Loupe
    magnifies it). The path is not part of save/restore: text leaves a
    current point after show_text, so every shape starts a new path."""
    cr.save()
    cr.new_path()
    if getattr(s, 'shadow', False) and not isinstance(s, SpotlightShape):
        cr.push_group()
        _shape_body(cr, s, show_caret, below)
        pat = cr.pop_group()
        off = shadow_offset(s)
        # a soft-ish shadow: a few offset copies of the shape's alpha
        for dx, dy, a in ((off, off * 1.3, 0.22), (off + 1, off * 1.3 + 1, 0.12),
                          (off - 1, off * 1.3 - 1, 0.12)):
            cr.save()
            cr.translate(dx, dy)
            cr.set_source_rgba(0, 0, 0, a)
            cr.mask(pat)
            cr.restore()
        cr.set_source(pat)
        cr.paint()
    else:
        _shape_body(cr, s, show_caret, below)
    cr.restore()


def draw_shapes(cr, doc, surface, caret_index=None, upto=None):
    """Draw doc.shapes[:upto] (all by default) in rotated-full-image
    coordinates; a Loupe magnifies the base image and the shapes before it."""
    shapes = doc.shapes if upto is None else doc.shapes[:upto]
    for i, s in enumerate(shapes):
        below = None
        if isinstance(s, LoupeShape):
            def below(c, i=i):
                draw_base(c, doc, surface, cairo.FILTER_GOOD)
                draw_shapes(c, doc, surface, None, i)
        draw_shape(cr, s, show_caret=(i == caret_index), below=below)


def draw_document(cr, doc, surface, filt=cairo.FILTER_GOOD, caret_index=None):
    """Draw base image + shapes in rotated-full-image coordinates."""
    draw_base(cr, doc, surface, filt)
    draw_shapes(cr, doc, surface, caret_index)


# ---------------------------------------------------------------- output
def render_output(doc, surface):
    """Full-resolution flattened image of the (cropped) document."""
    out = doc.output_rect
    w, h = int(round(out.w)), int(round(out.h))
    target = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(target)
    cr.translate(-int(round(out.x)), -int(round(out.y)))
    # integer translations + 90-degree turns: nearest keeps pixels exact
    draw_document(cr, doc, surface, filt=cairo.FILTER_NEAREST)
    target.flush()
    return target


# file extension -> (writer, GdkPixbuf format name)
_PIXBUF_FORMATS = {'.jpg': 'jpeg', '.jpeg': 'jpeg', '.tif': 'tiff', '.tiff': 'tiff',
                   '.bmp': 'bmp', '.webp': 'webp', '.avif': 'avif'}


def output_format(path):
    """'png', 'pdf' or a GdkPixbuf saver name, from the file extension, so
    Done keeps the file's type (the `type` setting may be jpg/tiff/pdf)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == '.pdf':
        return 'pdf'
    return _PIXBUF_FORMATS.get(ext, 'png')


def _write_pixbuf(target, tmp, fmt):
    gi.require_version('GdkPixbuf', '2.0')
    from gi.repository import GdkPixbuf
    if fmt in ('jpeg', 'bmp'):
        # no alpha in these formats: flatten onto white like a viewer would
        flat = cairo.ImageSurface(cairo.FORMAT_RGB24, target.get_width(), target.get_height())
        fc = cairo.Context(flat)
        fc.set_source_rgb(1, 1, 1)
        fc.paint()
        fc.set_source_surface(target, 0, 0)
        fc.paint()
        del fc
        flat.flush()
        target = flat
    buf = io.BytesIO()
    target.write_to_png(buf)
    loader = GdkPixbuf.PixbufLoader.new_with_type('png')
    loader.write(buf.getvalue())
    loader.close()
    pixbuf = loader.get_pixbuf()
    if fmt == 'jpeg':
        pixbuf.savev(tmp, fmt, ['quality'], ['95'])
    else:
        pixbuf.savev(tmp, fmt, [], [])


def _write_pdf(target, tmp):
    w, h = target.get_width(), target.get_height()
    pdf = cairo.PDFSurface(tmp, w, h)      # 1 image px = 1 pt
    cr = cairo.Context(pdf)
    cr.set_source_surface(target, 0, 0)
    cr.paint()
    del cr
    pdf.finish()


def write_atomic(target, path):
    """Write `target` to `path` in the format its extension names, via a temp
    file in the same folder, keeping the original file's permissions."""
    fmt = output_format(path)
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix='.macshot-markup-', suffix='.tmp', dir=directory)
    os.close(fd)
    try:
        if fmt == 'png':
            target.write_to_png(tmp)
        elif fmt == 'pdf':
            _write_pdf(target, tmp)
        else:
            _write_pixbuf(target, tmp, fmt)
        try:
            os.chmod(tmp, os.stat(path).st_mode & 0o7777)
        except OSError:
            os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


write_png_atomic = write_atomic   # backwards-compatible name


def save(doc, surface, path):
    write_atomic(render_output(doc, surface), path)
