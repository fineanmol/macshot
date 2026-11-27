import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'app'))

try:
    import cairo
    from macshot.markup import render
    HAVE_CAIRO = True
except Exception:  # noqa: BLE001 - cairo / Pango missing: skip
    HAVE_CAIRO = False

from macshot.markup.editor import Editor  # noqa: E402
from macshot.markup.model import (HighlighterShape, LineShape, OvalShape, Rect,  # noqa: E402
                                  RectShape, TextShape)


def make_image(w, h):
    """Each pixel encodes its own coordinates: R = x, G = y, B = 7."""
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    stride = surf.get_stride()
    data = surf.get_data()
    for y in range(h):
        for x in range(w):
            o = y * stride + x * 4
            data[o:o + 4] = bytes((7, y, x, 255))   # BGRA little-endian
    surf.mark_dirty()
    return surf


def pixel(surf, x, y):
    surf.flush()
    o = y * surf.get_stride() + x * 4
    b, g, r, a = surf.get_data()[o:o + 4]
    return (r, g, b, a)


@unittest.skipUnless(HAVE_CAIRO, 'pycairo / PangoCairo not available')
class RenderTest(unittest.TestCase):
    def test_output_size_and_pixels_exact(self):
        img = make_image(40, 30)
        ed = Editor(40, 30)
        out = render.render_output(ed.doc, img)
        self.assertEqual((out.get_width(), out.get_height()), (40, 30))
        for x, y in [(0, 0), (39, 29), (17, 5)]:
            self.assertEqual(pixel(out, x, y), (x, y, 7, 255))

    def test_crop_writes_only_cropped_pixels(self):
        img = make_image(40, 30)
        ed = Editor(40, 30)
        ed.doc.set_crop(Rect(5, 7, 10, 12))
        out = render.render_output(ed.doc, img)
        self.assertEqual((out.get_width(), out.get_height()), (10, 12))
        self.assertEqual(pixel(out, 0, 0), (5, 7, 7, 255))
        self.assertEqual(pixel(out, 9, 11), (14, 18, 7, 255))

    def test_rotation_cw_and_ccw(self):
        img = make_image(40, 30)
        ed = Editor(40, 30)
        ed.rotate(True)
        out = render.render_output(ed.doc, img)
        self.assertEqual((out.get_width(), out.get_height()), (30, 40))
        # rotated (X, Y) comes from base (Y, H - 1 - X)
        self.assertEqual(pixel(out, 0, 0), (0, 29, 7, 255))
        self.assertEqual(pixel(out, 29, 0), (0, 0, 7, 255))
        self.assertEqual(pixel(out, 0, 39), (39, 29, 7, 255))
        ed.rotate(False)
        ed.rotate(False)
        out = render.render_output(ed.doc, img)
        self.assertEqual(pixel(out, 0, 0), (39, 0, 7, 255))
        ed.rotate(False)
        out = render.render_output(ed.doc, img)
        self.assertEqual(pixel(out, 0, 0), (39, 29, 7, 255))

    def test_crop_on_rotated(self):
        img = make_image(40, 30)
        ed = Editor(40, 30)
        ed.rotate(True)
        ed.doc.set_crop(Rect(2, 3, 5, 6))
        out = render.render_output(ed.doc, img)
        self.assertEqual((out.get_width(), out.get_height()), (5, 6))
        # rotated (2, 3) <- base (3, 29 - 2)
        self.assertEqual(pixel(out, 0, 0), (3, 27, 7, 255))

    def test_annotations_drawn_at_full_resolution(self):
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 100)
        cr = cairo.Context(surf)
        cr.set_source_rgb(1, 1, 1)
        cr.paint()
        ed = Editor(200, 100)
        ed.doc.shapes.append(RectShape(stroke=(1, 0, 0, 1), width=4, x0=20, y0=20,
                                       x1=60, y1=60, fill=(0, 0, 1, 1)))
        ed.doc.shapes.append(LineShape(stroke=(0, 1, 0, 1), width=6, x1=100, y1=50,
                                       x2=190, y2=50, arrow=True, mid=(145, 30)))
        ed.doc.shapes.append(OvalShape(stroke=(0, 0, 0, 1), width=2, x0=100, y0=70,
                                       x1=140, y1=95))
        ed.doc.shapes.append(HighlighterShape(stroke=(1, 1, 0, 1), width=10,
                                              points=[(0, 90), (90, 90)]))
        ed.doc.shapes.append(TextShape(stroke=(0, 0, 0, 1), x=150, y=5, text='Hi', size=14))
        out = render.render_output(ed.doc, surf)
        self.assertEqual(pixel(out, 20, 40)[:3], (255, 0, 0))     # border
        self.assertEqual(pixel(out, 40, 40)[:3], (0, 0, 255))     # fill
        self.assertEqual(pixel(out, 145, 30)[:3], (0, 255, 0))    # curve through mid
        self.assertEqual(pixel(out, 5, 5)[:3], (255, 255, 255))   # untouched
        r, g, b, _ = pixel(out, 50, 90)                           # translucent yellow
        self.assertTrue(r > 240 and g > 240 and 100 < b < 220, (r, g, b))
        self.assertGreater(ed.doc.shapes[-1].ext_w, 0)            # Pango measured text

    def test_text_does_not_join_the_next_shape(self):
        # cairo's show_text leaves a current point; a following oval's arc must not
        # get a line from the end of the text to its start (found driving the editor)
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 300, 200)
        cr = cairo.Context(surf)
        cr.set_source_rgb(1, 1, 1)
        cr.paint()
        ed = Editor(300, 200)
        ed.doc.shapes.append(TextShape(stroke=(1, 0, 0, 1), x=10, y=10, text='Hello', size=20))
        ed.doc.shapes.append(OvalShape(stroke=(1, 0, 0, 1), width=4, x0=150, y0=100,
                                       x1=250, y1=180))
        out = render.render_output(ed.doc, surf)
        self.assertEqual(pixel(out, 250, 140)[:3], (255, 0, 0))   # oval's right point
        # around the segment from the text's end (~x 60, y 28) to (250, 140)
        for t in (0.2, 0.4, 0.55):
            cx, cy = round(60 + (250 - 60) * t), round(28 + (140 - 28) * t)
            for x in range(cx - 4, cx + 5):
                for y in range(cy - 4, cy + 5):
                    self.assertEqual(pixel(out, x, y)[:3], (255, 255, 255), (x, y))

    def test_save_roundtrip_atomic(self):
        img = make_image(20, 10)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'Screenshot test.png')
            img.write_to_png(path)
            loaded = render.load_surface(path)
            self.assertEqual((loaded.get_width(), loaded.get_height()), (20, 10))
            ed = Editor(20, 10)
            ed.doc.set_crop(Rect(1, 2, 3, 4))
            render.save(ed.doc, loaded, path)
            again = cairo.ImageSurface.create_from_png(path)
            self.assertEqual((again.get_width(), again.get_height()), (3, 4))
            self.assertEqual(pixel(again, 0, 0), (1, 2, 7, 255))
            self.assertEqual(sorted(os.listdir(d)), ['Screenshot test.png'])

    def test_save_keeps_the_files_format(self):
        img = make_image(20, 10)
        magic = {'a.jpg': b'\xff\xd8\xff', 'b.tiff': (b'II*\x00', b'MM\x00*'),
                 'c.pdf': b'%PDF', 'd.png': b'\x89PNG'}
        with tempfile.TemporaryDirectory() as d:
            for name, want in magic.items():
                path = os.path.join(d, name)
                open(path, 'wb').close()
                ed = Editor(20, 10)
                ed.doc.set_crop(Rect(0, 0, 8, 6))
                render.save(ed.doc, img, path)
                with open(path, 'rb') as f:
                    head = f.read(4)
                wants = want if isinstance(want, tuple) else (want,)
                self.assertTrue(any(head.startswith(w) for w in wants), (name, head))
                if not name.endswith('.pdf'):
                    back = render.load_surface(path)
                    self.assertEqual((back.get_width(), back.get_height()), (8, 6))
            self.assertEqual(sorted(os.listdir(d)), sorted(magic))


if __name__ == '__main__':
    unittest.main()
