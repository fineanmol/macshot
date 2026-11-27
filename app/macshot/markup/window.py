"""Markup editor window (GTK 4 + libadwaita)."""

import math
import os
import sys

import cairo
import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('Graphene', '1.0')
from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gtk  # noqa: E402

from . import render  # noqa: E402
from .editor import Editor  # noqa: E402
from .model import PALETTE, LineShape, TextShape, fit_transform  # noqa: E402

HANDLE_RADIUS = 5.0       # px on screen
HIT_TOL = 7.0             # px on screen for shapes / handles
CROP_SNAP = 8.0           # px on screen: crop edges snap to the image border
ACCENT = (0.21, 0.52, 0.89)
MID_GREEN = (0.20, 0.78, 0.35)

# Tools in the main row (macOS order: Sketch, Draw, Shapes, Text, Crop). The
# common shapes stay one click away; the rest of macOS's Shapes menu sits in
# the "More Shapes" popover.
TOOL_INFO = (
    ('sketch', 'Sketch (a drawn shape snaps to a clean one)'),
    ('draw', 'Draw'),
    ('highlighter', 'Highlighter'),
    ('line', 'Line'),
    ('arrow', 'Arrow'),
    ('rect', 'Rectangle'),
    ('oval', 'Oval'),
)
MORE_SHAPES = (
    ('roundrect', 'Rounded Rectangle'),
    ('bubble', 'Speech Bubble'),
    ('star', 'Star'),
    ('polygon', 'Polygon'),
    ('spotlight', 'Highlight'),
    ('loupe', 'Loupe'),
)
GREEN_HANDLES = ('mid', 'radius', 'points', 'sides', 'tail', 'mag')
HEADS = (('none', 'No Arrowheads', False, False), ('start', 'Arrowhead at Start', True, False),
         ('end', 'Arrowhead at End', False, True), ('both', 'Arrowheads at Both Ends', True, True))
ALIGN_INFO = (('left', 'format-justify-left-symbolic', 'Align Left'),
              ('center', 'format-justify-center-symbolic', 'Centre'),
              ('right', 'format-justify-right-symbolic', 'Align Right'))
SHARE_INFO = (('copy', 'edit-copy-symbolic', 'Copy'),
              ('show', 'folder-open-symbolic', 'Show in Files'),
              ('openwith', 'view-app-grid-symbolic', 'Open With…'))

CSS = b'''
.macshot-markup .mk-toolbar { padding: 4px 8px; }
.macshot-markup .mk-toolbar > separator { margin: 4px 6px; }
.macshot-markup .mk-active { background-color: alpha(currentColor, 0.15); }
.macshot-markup .mk-section { font-weight: bold; font-size: 0.85em; opacity: 0.7; }
.macshot-markup .mk-item { padding: 4px 8px; }
'''


# --------------------------------------------------------------------------
# Cairo-drawn widgets
#
# GtkDrawingArea hands Python a cairo.Context only when the PyGObject cairo
# bridge (python3-gi-cairo) is installed, and it is not guaranteed to be. So
# widgets paint with plain pycairo into an ImageSurface that becomes a
# Gdk.MemoryTexture in the snapshot.
# --------------------------------------------------------------------------

_TEXTURE_FORMAT = (Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED if sys.byteorder == 'little'
                   else Gdk.MemoryFormat.A8R8G8B8_PREMULTIPLIED)


def surface_to_texture(surf):
    surf.flush()
    data = GLib.Bytes.new(bytes(surf.get_data()))
    return Gdk.MemoryTexture.new(surf.get_width(), surf.get_height(), _TEXTURE_FORMAT,
                                 data, surf.get_stride())


class CairoWidget(Gtk.Widget):
    """Widget painted by ``paint(cr, width, height)`` in logical pixels."""

    def __init__(self, width=0, height=0):
        super().__init__()
        self._req_w = width
        self._req_h = height

    def do_measure(self, orientation, for_size):
        n = self._req_w if orientation == Gtk.Orientation.HORIZONTAL else self._req_h
        return (n, n, -1, -1)

    def device_scale(self):
        native = self.get_native()
        surface = native.get_surface() if native is not None else None
        if surface is not None and hasattr(surface, 'get_scale'):
            return max(1.0, float(surface.get_scale()))
        return float(max(1, self.get_scale_factor()))

    def do_snapshot(self, snapshot):
        w, h = self.get_width(), self.get_height()
        if w <= 0 or h <= 0:
            return
        scale = self.device_scale()
        pw, ph = int(math.ceil(w * scale)), int(math.ceil(h * scale))
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, pw, ph)
        cr = cairo.Context(surf)
        cr.scale(pw / w, ph / h)
        self.paint(cr, w, h)
        del cr
        rect = Graphene.Rect().init(0, 0, w, h)
        snapshot.append_texture(surface_to_texture(surf), rect)

    def paint(self, cr, w, h):
        pass


class Canvas(CairoWidget):
    def __init__(self, painter):
        super().__init__(64, 64)
        self._painter = painter

    def paint(self, cr, w, h):
        self._painter(cr, w, h)


class ToolIcon(CairoWidget):
    """16 px tool glyph drawn in the current foreground colour."""

    def __init__(self, kind):
        super().__init__(16, 16)
        self.kind = kind

    def set_kind(self, kind):
        self.kind = kind
        self.queue_draw()

    def paint(self, cr, w, h):
        c = self.get_color()
        cr.set_source_rgba(c.red, c.green, c.blue, c.alpha)
        cr.set_line_width(1.6)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        paint_icon(cr, self.kind, c)


def _arrow_tri(cr, tip, ux, uy, size=4.5):
    px, py = -uy, ux
    bx, by = tip[0] - ux * size, tip[1] - uy * size
    cr.move_to(*tip)
    cr.line_to(bx + px * size * 0.6, by + py * size * 0.6)
    cr.line_to(bx - px * size * 0.6, by - py * size * 0.6)
    cr.close_path()
    cr.fill()


def paint_icon(cr, k, c):  # noqa: C901 - one branch per glyph
    if k == 'crop':
        cr.move_to(4, 1.5); cr.line_to(4, 12); cr.line_to(14.5, 12)
        cr.move_to(1.5, 4); cr.line_to(12, 4); cr.line_to(12, 14.5)
        cr.stroke()
    elif k == 'arrow':
        cr.move_to(2.5, 13.5); cr.line_to(12.5, 3.5); cr.stroke()
        cr.move_to(14, 2); cr.line_to(7.5, 3.5); cr.line_to(12.5, 8.5)
        cr.close_path(); cr.fill()
    elif k == 'line':
        cr.move_to(2.5, 13.5); cr.line_to(13.5, 2.5); cr.stroke()
    elif k == 'rect':
        cr.rectangle(2, 3.5, 12, 9); cr.stroke()
    elif k == 'roundrect':
        render._rounded_rect(cr, 2, 3.5, 12, 9, 3); cr.stroke()
    elif k == 'oval':
        cr.save(); cr.translate(8, 8); cr.scale(6.2, 4.8)
        cr.arc(0, 0, 1, 0, 2 * math.pi); cr.restore(); cr.stroke()
    elif k == 'bubble':
        from .model import bubble_outline
        render._poly(cr, bubble_outline(1.5, 2, 14.5, 10.5, 4.5, 14.5)); cr.stroke()
    elif k == 'star':
        from .model import star_vertices
        render._poly(cr, star_vertices(1, 1, 15, 15, 5)); cr.stroke()
    elif k == 'polygon':
        from .model import polygon_vertices
        render._poly(cr, polygon_vertices(1.5, 1.5, 14.5, 15, 6)); cr.stroke()
    elif k == 'spotlight':
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.rectangle(0.5, 1.5, 15, 13)
        render._rounded_rect(cr, 4, 4.5, 8, 7, 2)
        cr.save(); cr.set_source_rgba(c.red, c.green, c.blue, 0.55); cr.fill(); cr.restore()
    elif k == 'loupe':
        cr.arc(6.5, 6.5, 4.8, 0, 2 * math.pi); cr.stroke()
        cr.set_line_width(2.4); cr.move_to(10.2, 10.2); cr.line_to(14, 14); cr.stroke()
    elif k == 'shapes':
        cr.rectangle(1.5, 1.5, 8, 8); cr.stroke()
        cr.arc(10, 10, 4.5, 0, 2 * math.pi); cr.stroke()
    elif k == 'sketch':
        cr.move_to(1.5, 11); cr.curve_to(3, 3, 6, 3, 7, 8); cr.curve_to(8, 13, 11, 13, 14.5, 4)
        cr.stroke()
        cr.save(); cr.set_line_width(1); cr.set_dash([1.5, 1.5])
        cr.rectangle(1, 1, 14, 14); cr.stroke(); cr.restore()
    elif k == 'draw':
        cr.move_to(1.5, 12); cr.curve_to(4, 6, 7, 14, 9.5, 9); cr.stroke()
        cr.move_to(9.5, 9); cr.line_to(14.5, 2); cr.stroke()
        cr.save(); cr.set_line_width(3); cr.move_to(12, 5.5); cr.line_to(14.5, 2); cr.stroke(); cr.restore()
    elif k == 'text':
        cr.select_font_face('Sans', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(14)
        ext = cr.text_extents('A')
        cr.move_to(8 - ext.width / 2 - ext.x_bearing, 8 - ext.height / 2 - ext.y_bearing)
        cr.show_text('A')
    elif k == 'textstyle':
        cr.select_font_face('Serif', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(13)
        cr.move_to(0, 13); cr.show_text('A')
        cr.select_font_face('Sans', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(10)
        cr.move_to(9, 13); cr.show_text('a')
    elif k == 'highlighter':
        cr.save()
        cr.set_line_width(5)
        cr.set_source_rgba(c.red, c.green, c.blue, 0.45)
        cr.move_to(2.5, 11); cr.curve_to(6, 5, 9, 13, 13.5, 5)
        cr.stroke(); cr.restore()
    elif k in ('width', 'style'):
        for i, lw in enumerate((1, 2.2, 3.6)):
            cr.set_line_width(lw)
            y = 3.5 + i * 4.5
            if k == 'style' and i == 0:
                cr.save(); cr.set_dash([2, 2]); cr.move_to(2, y); cr.line_to(14, y)
                cr.stroke(); cr.restore()
                continue
            cr.move_to(2, y); cr.line_to(14, y); cr.stroke()
    elif k == 'solid':
        cr.set_line_width(2); cr.move_to(1.5, 8); cr.line_to(14.5, 8); cr.stroke()
    elif k == 'dashed':
        cr.set_line_width(2); cr.set_line_cap(cairo.LINE_CAP_BUTT); cr.set_dash([3, 2])
        cr.move_to(1, 8); cr.line_to(15, 8); cr.stroke()
    elif k.startswith('head-'):
        which = k[5:]
        x0 = 6 if which in ('start', 'both') else 1.5
        x1 = 10 if which in ('end', 'both') else 14.5
        cr.set_line_width(1.6)
        cr.move_to(x0, 8); cr.line_to(x1, 8); cr.stroke()
        if which in ('start', 'both'):
            _arrow_tri(cr, (1, 8), -1, 0, 5.5)
        if which in ('end', 'both'):
            _arrow_tri(cr, (15, 8), 1, 0, 5.5)
    elif k == 'shadow':
        cr.save(); cr.set_source_rgba(c.red, c.green, c.blue, 0.35)
        cr.rectangle(4.5, 4.5, 10, 10); cr.fill(); cr.restore()
        cr.rectangle(1.5, 1.5, 10, 10); cr.stroke()


class Swatch(CairoWidget):
    """Colour chip. mode 'ring' (border colour) or 'fill'. color None = none."""

    def __init__(self, color, mode='fill', size=18):
        super().__init__(size, size)
        self.color = color
        self.mode = mode

    def set_color(self, color):
        self.color = color
        self.queue_draw()

    def paint(self, cr, w, h):
        r = min(w, h) / 2 - 1.5
        cx, cy = w / 2, h / 2
        fg = self.get_color()
        if self.color is None:
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.5)
            cr.set_line_width(1.2)
            cr.stroke()
            cr.move_to(cx - r * 0.7, cy + r * 0.7)
            cr.line_to(cx + r * 0.7, cy - r * 0.7)
            cr.set_source_rgb(0.9, 0.2, 0.2)
            cr.set_line_width(1.6)
            cr.stroke()
            return
        col = self.color
        if self.mode == 'ring':
            cr.arc(cx, cy, r - 2, 0, 2 * math.pi)
            cr.set_source_rgba(*col[:3], col[3] if len(col) > 3 else 1)
            cr.set_line_width(4)
            cr.stroke()
        else:
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.set_source_rgba(*col[:3], col[3] if len(col) > 3 else 1)
            cr.fill_preserve()
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.35)
            cr.set_line_width(1)
            cr.stroke()


SHARE_KEEP_S = 3600       # rendered copies handed to other apps are kept this long


def _prune_old(folder, max_age):
    """Remove files in ``folder`` older than ``max_age`` seconds (the app
    they were handed to has long since read them)."""
    import time
    now = time.time()
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return
    for e in entries:
        try:
            if e.is_file() and now - e.stat().st_mtime > max_age:
                os.unlink(e.path)
        except OSError:
            pass


_CSS_DONE = []


def _install_css():
    if _CSS_DONE:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS, -1)
    Gtk.StyleContext.add_provider_for_display(display, provider,
                                              Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    _CSS_DONE.append(provider)


def _rgba_tuple(rgba):
    return (rgba.red, rgba.green, rgba.blue, rgba.alpha)


def _make_checker():
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, 16, 16)
    cr = cairo.Context(surf)
    cr.set_source_rgb(0.85, 0.85, 0.85)
    cr.paint()
    cr.set_source_rgb(0.65, 0.65, 0.65)
    cr.rectangle(0, 0, 8, 8)
    cr.rectangle(8, 8, 8, 8)
    cr.fill()
    pat = cairo.SurfacePattern(surf)
    pat.set_extend(cairo.EXTEND_REPEAT)
    return pat


# --------------------------------------------------------------------------
# Window
# --------------------------------------------------------------------------

class MarkupWindow(Adw.ApplicationWindow):

    def __init__(self, app, path, on_done=None, surface=None, title=None):
        super().__init__(application=app)
        self.path = path
        self._on_done = on_done
        self._finished = False
        self._allow_close = False
        self._syncing = False
        self._transform = None
        self._drag_start = None
        self._drag_transform = None
        self._text_index = None
        self._checker = _make_checker()
        self._base_cache = None
        self._menu_pops = []          # colour / style popovers (key shortcuts stay off while open)
        self._stylus_pressure = None
        self._share_tmp = None

        self.surface = surface if surface is not None else render.load_surface(path)
        self.editor = Editor(self.surface.get_width(), self.surface.get_height())
        self.editor.listeners.append(self._on_editor_changed)

        name = title or os.path.basename(path)
        self._title_name = name
        self.set_title('Markup — %s' % name)
        self.add_css_class('macshot-markup')
        iw, ih = self.surface.get_width(), self.surface.get_height()
        self.set_default_size(int(min(max(iw + 64, 720), 1400)),
                              int(min(max(ih + 150, 480), 900)))

        self._build_ui(name)
        self.connect('close-request', self._on_close_request)
        self._on_editor_changed()

    # ------------------------------------------------------------------ UI
    def _build_ui(self, name):
        _install_css()
        self.ui = {}                 # name -> widget (tests and sync)
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.title_widget = Adw.WindowTitle(title='Markup — %s' % name)
        header.set_title_widget(self.title_widget)

        self.undo_btn = self._icon_button('edit-undo-symbolic', 'Undo (Ctrl+Z)',
                                          lambda *_: self.editor.undo())
        self.redo_btn = self._icon_button('edit-redo-symbolic', 'Redo (Ctrl+Shift+Z)',
                                          lambda *_: self.editor.redo())
        header.pack_start(self.undo_btn)
        header.pack_start(self.redo_btn)

        done = Gtk.Button(label='Done')
        done.add_css_class('suggested-action')
        done.set_tooltip_text('Save the markup over the original file')
        done.connect('clicked', lambda *_: self._do_done())
        self.ui['done'] = done
        header.pack_end(done)
        self.revert_btn = Gtk.Button(label='Revert')
        self.revert_btn.set_tooltip_text('Discard every edit')
        self.revert_btn.connect('clicked', lambda *_: self.editor.revert())
        header.pack_end(self.revert_btn)
        self.ui['delete'] = self._icon_button('user-trash-symbolic', 'Delete (move to Trash)',
                                              lambda *_: self._do_delete())
        header.pack_end(self.ui['delete'])
        view.add_top_bar(header)

        # tool row: Sketch, Draw, Shapes, Text, Crop | Style, Border, Fill, Text style |
        # Rotate | Share
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        bar.add_css_class('toolbar')
        bar.add_css_class('mk-toolbar')
        bar.set_halign(Gtk.Align.CENTER)
        self.toolbar = bar

        self.tool_btns = {}
        for tool, label in TOOL_INFO:
            b = Gtk.ToggleButton(child=ToolIcon(tool))
            b.set_tooltip_text(label)
            b.add_css_class('flat')
            b.connect('toggled', self._on_tool_toggled, tool)
            self.tool_btns[tool] = b
            bar.append(b)
        bar.append(self._more_shapes_menu())

        b = Gtk.ToggleButton(child=ToolIcon('text'))
        b.set_tooltip_text('Text (double-click a text box to edit it)')
        b.add_css_class('flat')
        b.connect('toggled', self._on_tool_toggled, 'text')
        self.tool_btns['text'] = b
        bar.append(b)

        self.crop_btn = Gtk.ToggleButton(child=ToolIcon('crop'))
        self.crop_btn.set_tooltip_text('Crop (Enter or Crop again to apply, Esc to cancel)')
        self.crop_btn.add_css_class('flat')
        self.crop_btn.connect('toggled', self._on_crop_toggled)
        bar.append(self.crop_btn)
        bar.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

        bar.append(self._style_menu())
        self.stroke_swatch = Swatch(self.editor.stroke, 'ring')
        bar.append(self._color_menu(self.stroke_swatch, 'Border Colour', fill=False))
        self.fill_swatch = Swatch(self.editor.fill, 'fill')
        bar.append(self._color_menu(self.fill_swatch, 'Fill Colour', fill=True))
        bar.append(self._text_style_menu())
        bar.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

        self.ui['rotl'] = self._icon_button('object-rotate-left-symbolic', 'Rotate Left',
                                            lambda *_: self.editor.rotate(False), flat=True)
        self.ui['rotr'] = self._icon_button('object-rotate-right-symbolic', 'Rotate Right',
                                            lambda *_: self.editor.rotate(True), flat=True)
        bar.append(self.ui['rotl'])
        bar.append(self.ui['rotr'])
        bar.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        bar.append(self._share_menu())

        view.add_top_bar(bar)

        self.area = Canvas(self._draw)
        self.area.set_hexpand(True)
        self.area.set_vexpand(True)
        self.area.set_focusable(True)
        view.set_content(self.area)
        self.set_content(view)

        drag = Gtk.GestureDrag(button=Gdk.BUTTON_PRIMARY)
        drag.connect('drag-begin', self._on_drag_begin)
        drag.connect('drag-update', self._on_drag_update)
        drag.connect('drag-end', self._on_drag_end)
        drag.connect('cancel', lambda *_: self.editor.end_drag())
        self.area.add_controller(drag)

        # pen pressure for Draw: recorded only, never claims the sequence
        stylus = Gtk.GestureStylus()
        stylus.connect('down', self._on_stylus)
        stylus.connect('motion', self._on_stylus)
        stylus.connect('up', lambda *_: setattr(self, '_stylus_pressure', None))
        self.area.add_controller(stylus)

        click = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY)
        click.connect('pressed', self._on_click_pressed)
        self.area.add_controller(click)

        motion = Gtk.EventControllerMotion()
        motion.connect('motion', self._on_motion)
        self.area.add_controller(motion)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect('key-pressed', self._on_key_pressed)
        keys.connect('key-released', self._on_key_released)
        self.add_controller(keys)

        # in-place text editor
        self.text_pop = Gtk.Popover()
        self.text_pop.set_position(Gtk.PositionType.BOTTOM)
        self.text_entry = Gtk.Entry()
        self.text_entry.set_width_chars(24)
        self.text_entry.set_placeholder_text('Text')
        self.text_entry.connect('changed', self._on_text_changed)
        self.text_entry.connect('activate', lambda *_: self.text_pop.popdown())
        self.text_pop.set_child(self.text_entry)
        self.text_pop.set_parent(self.area)
        self.text_pop.connect('closed', self._on_text_closed)

        # after Sketch recognised a shape: offer the original drawing instead
        self.sketch_pop = Gtk.Popover()
        self.sketch_pop.set_autohide(False)
        self.sketch_pop.set_position(Gtk.PositionType.TOP)
        orig = Gtk.Button(label='Use Original Drawing')
        orig.add_css_class('flat')
        orig.connect('clicked', lambda *_: self.editor.use_sketch_original())
        self.ui['sketch_original'] = orig
        self.sketch_pop.set_child(orig)
        self.sketch_pop.set_parent(self.area)
        self._sketch_shown = None

    def _icon_button(self, icon, tip, cb, flat=False):
        b = Gtk.Button(icon_name=icon)
        b.set_tooltip_text(tip)
        if flat:
            b.add_css_class('flat')
        b.connect('clicked', cb)
        return b

    def _popover_box(self, pop, spacing=6, margin=8):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
        for m in ('top', 'bottom', 'start', 'end'):
            getattr(box, 'set_margin_' + m)(margin)
        pop.set_child(box)
        return box

    def _menu_button(self, child, tip, key):
        btn = Gtk.MenuButton(child=child)
        btn.set_tooltip_text(tip)
        btn.add_css_class('flat')
        pop = Gtk.Popover()
        btn.set_popover(pop)
        self._menu_pops.append(pop)
        self.ui[key] = btn
        return btn, pop

    def _section(self, box, title):
        lab = Gtk.Label(label=title, xalign=0)
        lab.add_css_class('mk-section')
        box.append(lab)

    def _more_shapes_menu(self):
        self.more_icon = ToolIcon('shapes')
        btn, pop = self._menu_button(self.more_icon, 'More Shapes', 'more')
        self.more_btn = btn
        box = self._popover_box(pop, 2, 6)
        self.extra_btns = {}
        for tool, label in MORE_SHAPES:
            row = Gtk.Box(spacing=10)
            row.append(ToolIcon(tool))
            row.append(Gtk.Label(label=label, xalign=0))
            b = Gtk.Button(child=row)
            b.add_css_class('flat')
            b.add_css_class('mk-item')
            b.connect('clicked', self._on_extra_shape, tool, pop)
            self.extra_btns[tool] = b
            self.ui['shape_' + tool] = b
            box.append(b)
        return btn

    def _on_extra_shape(self, _btn, tool, pop):
        pop.popdown()
        self.editor.set_tool(tool)

    def _color_menu(self, swatch, title, fill):
        btn, pop = self._menu_button(swatch, title, 'fill' if fill else 'border')
        box = self._popover_box(pop, 6, 6)
        self._section(box, title)
        box.append(self._palette_grid(lambda col: self._on_palette(None, col, fill, pop),
                                      'fill' if fill else 'border'))
        if fill:
            none_btn = Gtk.Button(label='No Fill')
            none_btn.connect('clicked', self._on_palette, None, True, pop)
            box.append(none_btn)
        custom = Gtk.Button(label='Custom…')
        custom.connect('clicked', self._on_custom_color, fill, pop)
        box.append(custom)
        return btn

    def _palette_grid(self, cb, key):
        grid = Gtk.Grid(column_spacing=4, row_spacing=4)
        for i, col in enumerate(PALETTE):
            b = Gtk.Button(child=Swatch(col, 'fill', 22))
            b.add_css_class('flat')
            b.add_css_class('circular')
            b.connect('clicked', lambda _b, c=col: cb(c))
            self.ui['%s_%d' % (key, i)] = b
            grid.attach(b, i % 5, i // 5, 1, 1)
        return grid

    def _toggle_group(self, items, cb, key):
        """Linked toggle buttons, one active: items [(value, child, tooltip)]."""
        row = Gtk.Box()
        row.add_css_class('linked')
        group = None
        btns = {}
        for value, child, tip in items:
            b = Gtk.ToggleButton(child=child) if not isinstance(child, str) else \
                Gtk.ToggleButton(label=child)
            b.set_tooltip_text(tip)
            if group is None:
                group = b
            else:
                b.set_group(group)
            b.connect('toggled', lambda bb, v=value: (bb.get_active() and not self._syncing
                                                      and cb(v)))
            btns[value] = b
            self.ui['%s_%s' % (key, value)] = b
            row.append(b)
        return row, btns

    def _style_menu(self):
        btn, pop = self._menu_button(ToolIcon('style'), 'Shape Style', 'style')
        box = self._popover_box(pop, 6, 10)
        self._section(box, 'Line Width')
        self.width_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 30, 1)
        self.width_scale.set_value(self.editor.line_width)
        self.width_scale.set_draw_value(True)
        self.width_scale.set_digits(0)
        self.width_scale.set_size_request(220, -1)
        self.width_scale.connect('value-changed',
                                 lambda s: self._styled(self.editor.set_line_width, s))
        box.append(self.width_scale)
        self._section(box, 'Line')
        row, self.dash_btns = self._toggle_group(
            ((False, ToolIcon('solid'), 'Solid'), (True, ToolIcon('dashed'), 'Dashed')),
            self.editor.set_dash, 'dash')
        box.append(row)
        self._section(box, 'Arrowheads')
        row, self.head_btns = self._toggle_group(
            [(k, ToolIcon('head-' + k), tip) for k, tip, _s, _e in HEADS],
            self._on_heads, 'heads')
        box.append(row)
        srow = Gtk.Box(spacing=12)
        lab = Gtk.Label(label='Shadow', xalign=0, hexpand=True)
        srow.append(lab)
        self.shadow_switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.shadow_switch.connect('notify::active', self._on_shadow_switch)
        self.ui['shadow'] = self.shadow_switch
        srow.append(self.shadow_switch)
        box.append(srow)
        return btn

    def _on_heads(self, key):
        for k, _tip, start, end in HEADS:
            if k == key:
                self.editor.set_arrowheads(start, end)

    def _on_shadow_switch(self, sw, _pspec):
        if not self._syncing:
            self.editor.set_shadow(sw.get_active())

    def _text_style_menu(self):
        btn, pop = self._menu_button(ToolIcon('textstyle'), 'Text Style', 'textstyle')
        box = self._popover_box(pop, 6, 10)
        self._section(box, 'Font')
        self.font_btn = Gtk.Button(label=self._font_label())
        self.font_btn.set_tooltip_text('Choose a font')
        self.font_btn.connect('clicked', self._on_choose_font, pop)
        self.ui['font'] = self.font_btn
        box.append(self.font_btn)
        self.size_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 8, 160, 1)
        self.size_scale.set_value(self.editor.text_size)
        self.size_scale.set_draw_value(True)
        self.size_scale.set_digits(0)
        self.size_scale.set_size_request(220, -1)
        self.size_scale.connect('value-changed',
                                lambda s: self._styled(self.editor.set_text_size, s))
        box.append(self.size_scale)
        row = Gtk.Box(spacing=12)
        flags = Gtk.Box()
        flags.add_css_class('linked')
        self.flag_btns = {}
        for flag, markup, tip in (('bold', '<b>B</b>', 'Bold'), ('italic', '<i>I</i>', 'Italic'),
                                  ('underline', '<u>U</u>', 'Underline')):
            lab = Gtk.Label()
            lab.set_markup(markup)
            b = Gtk.ToggleButton(child=lab)
            b.set_tooltip_text(tip)
            b.connect('toggled', lambda bb, f=flag: (not self._syncing and
                                                     self.editor.set_text_flag(f, bb.get_active())))
            self.flag_btns[flag] = b
            self.ui['text_' + flag] = b
            flags.append(b)
        row.append(flags)
        align_row, self.align_btns = self._toggle_group(
            [(k, Gtk.Image.new_from_icon_name(icon), tip) for k, icon, tip in ALIGN_INFO],
            self.editor.set_text_align, 'align')
        row.append(align_row)
        box.append(row)
        self._section(box, 'Colour')
        box.append(self._palette_grid(self.editor.set_stroke, 'textcolor'))
        return btn

    def _font_label(self):
        return '%s %d' % (self.editor.text_font, round(self.editor.text_size))

    def _on_choose_font(self, _btn, pop):
        pop.popdown()
        gi.require_version('Pango', '1.0')
        from gi.repository import Pango
        desc = Pango.FontDescription.from_string(self._font_label())
        dialog = Gtk.FontDialog(title='Text Font', modal=True)

        def done(dlg, res):
            try:
                chosen = dlg.choose_font_finish(res)
            except GLib.Error:
                return
            if chosen is None:
                return
            size = chosen.get_size() / Pango.SCALE if chosen.get_size() > 0 else None
            self.editor.set_text_font(chosen.get_family(), size)
        dialog.choose_font(self, desc, None, done)

    def _share_menu(self):
        btn, pop = self._menu_button(Gtk.Image.new_from_icon_name('send-to-symbolic'),
                                     'Share', 'share')
        box = self._popover_box(pop, 2, 6)
        for key, icon, label in SHARE_INFO:
            row = Gtk.Box(spacing=10)
            row.append(Gtk.Image.new_from_icon_name(icon))
            row.append(Gtk.Label(label=label, xalign=0))
            b = Gtk.Button(child=row)
            b.add_css_class('flat')
            b.add_css_class('mk-item')
            b.connect('clicked', self._on_share, key, pop)
            self.ui['share_' + key] = b
            box.append(b)
        return btn

    def _styled(self, setter, scale):
        if not self._syncing:
            setter(scale.get_value())

    # ------------------------------------------------------------ sync UI
    def _on_editor_changed(self):
        ed = self.editor
        shape = ed.selected_shape
        self._syncing = True
        try:
            self.crop_btn.set_active(ed.cropping)
            for tool, b in self.tool_btns.items():
                b.set_active(ed.tool == tool)
            extra = ed.tool if ed.tool in dict(MORE_SHAPES) else None
            self.more_icon.set_kind(extra or 'shapes')
            if extra:
                self.more_btn.add_css_class('mk-active')
            else:
                self.more_btn.remove_css_class('mk-active')
            self.stroke_swatch.set_color(ed.stroke)
            self.fill_swatch.set_color(ed.fill)
            # style controls show the selected shape's style, else the defaults
            dash = shape.dash if shape is not None else ed.dash
            shadow = shape.shadow if shape is not None else ed.shadow
            self.dash_btns[bool(dash)].set_active(True)
            self.shadow_switch.set_active(bool(shadow))
            if isinstance(shape, LineShape):
                heads = (shape.arrow_start, shape.arrow)
            else:
                heads = (ed.arrow_start, ed.arrow_end)
            for k, _tip, start, end in HEADS:
                if (start, end) == heads:
                    self.head_btns[k].set_active(True)
            text = shape if isinstance(shape, TextShape) else None
            for flag, b in self.flag_btns.items():
                b.set_active(getattr(text, flag) if text else getattr(ed, 'text_' + flag))
            self.align_btns[text.align if text else ed.text_align].set_active(True)
            self.size_scale.set_value(text.size if text else ed.text_size)
            if text is not None:
                self.font_btn.set_label('%s %d' % (text.font, round(text.size)))
            else:
                self.font_btn.set_label(self._font_label())
        finally:
            self._syncing = False
        self.undo_btn.set_sensitive(ed.history.can_undo or ed.cropping)
        self.redo_btn.set_sensitive(ed.history.can_redo and not ed.cropping)
        self.revert_btn.set_sensitive(ed.dirty)
        out = ed.crop.rect if ed.cropping else ed.doc.output_rect
        self.title_widget.set_subtitle('%d × %d' % (round(out.w), round(out.h)))
        self._sync_sketch_popover()
        self.area.queue_draw()

    def _sync_sketch_popover(self):
        ch = self.editor.sketch_choice
        if ch is None:
            if self._sketch_shown is not None:
                self._sketch_shown = None
                self.sketch_pop.popdown()
            return
        if self._sketch_shown is ch:
            return
        self._sketch_shown = ch
        GLib.idle_add(self._show_sketch_popover, ch)

    def _show_sketch_popover(self, ch):
        if self.editor.sketch_choice is not ch or self.area.get_width() <= 0:
            return False
        t = self._current_transform()
        x0, y0, x1, y1 = ch['shape'].bounds()
        wx0, wy0 = t.to_widget(x0, y0)
        wx1, wy1 = t.to_widget(x1, y1)
        rect = Gdk.Rectangle()
        rect.x, rect.y = int(wx0), int(max(0, wy0))
        rect.width, rect.height = max(1, int(wx1 - wx0)), max(1, int(wy1 - wy0))
        self.sketch_pop.set_pointing_to(rect)
        self.sketch_pop.popup()
        return False

    def _on_crop_toggled(self, btn):
        if self._syncing:
            return
        if btn.get_active():
            self.editor.begin_crop()
        else:
            self.editor.apply_crop()

    def _on_tool_toggled(self, btn, tool):
        if self._syncing:
            return
        if btn.get_active():
            self.editor.set_tool(tool)
        elif self.editor.tool == tool:
            self.editor.set_tool('select')

    def _on_palette(self, _btn, color, fill, pop):
        pop.popdown()
        if fill:
            self.editor.set_fill(color)
        else:
            self.editor.set_stroke(color)

    def _on_custom_color(self, _btn, fill, pop):
        pop.popdown()
        current = self.editor.fill if fill else self.editor.stroke
        rgba = Gdk.RGBA()
        if current is not None:
            rgba.red, rgba.green, rgba.blue = current[:3]
            rgba.alpha = current[3] if len(current) > 3 else 1.0
        else:
            rgba.parse('#ffffff')
        dialog = Gtk.ColorDialog(title='Fill Colour' if fill else 'Border Colour',
                                 with_alpha=True, modal=True)

        def done(dlg, res):
            try:
                chosen = dlg.choose_rgba_finish(res)
            except GLib.Error:
                return
            if chosen is None:
                return
            if fill:
                self.editor.set_fill(_rgba_tuple(chosen))
            else:
                self.editor.set_stroke(_rgba_tuple(chosen))
        dialog.choose_rgba(self, rgba, None, done)

    # ------------------------------------------------------------ geometry
    def _current_transform(self):
        w, h = self.area.get_width(), self.area.get_height()
        return fit_transform(self.editor.view_rect(), w, h)

    def _tol(self, t):
        return HIT_TOL / t.scale

    def _shift(self, gesture):
        state = gesture.get_current_event_state()
        return bool(state & Gdk.ModifierType.SHIFT_MASK)

    def _alt(self, gesture):
        state = gesture.get_current_event_state()
        return bool(state & Gdk.ModifierType.ALT_MASK)

    def _on_stylus(self, gesture, _x, _y):
        ok, value = gesture.get_axis(Gdk.AxisUse.PRESSURE)
        self._stylus_pressure = value if ok else None

    def _pressure(self, gesture):
        """Pen pressure 0..1 from the stylus gesture or the event, else None."""
        if self._stylus_pressure is not None:
            return self._stylus_pressure
        ev = gesture.get_last_event(gesture.get_current_sequence())
        if ev is None:
            return None
        try:
            ok, value = ev.get_axis(Gdk.AxisUse.PRESSURE)
        except (TypeError, AttributeError):
            return None
        return value if ok else None

    # ------------------------------------------------------------ pointer
    def _on_drag_begin(self, gesture, x, y):
        self.area.grab_focus()
        t = self._current_transform()
        self._drag_transform = t
        self._drag_start = (x, y)
        ix, iy = t.to_image(x, y)
        res = self.editor.press(ix, iy, self._tol(t), self._shift(gesture),
                                alt=self._alt(gesture), pressure=self._pressure(gesture))
        if res and res[0] == 'edit-text':
            idx = res[1]
            GLib.idle_add(self._open_text_editor, idx, False)

    def _drag_point(self, gesture, dx, dy):
        t = self._drag_transform or self._current_transform()
        sx, sy = self._drag_start
        return t.to_image(sx + dx, sy + dy), t

    def _on_drag_update(self, gesture, dx, dy):
        if self._drag_start is None:
            return
        (ix, iy), t = self._drag_point(gesture, dx, dy)
        self.editor.motion(ix, iy, self._shift(gesture), CROP_SNAP / t.scale,
                           pressure=self._pressure(gesture))

    def _on_drag_end(self, gesture, dx, dy):
        if self._drag_start is None:
            return
        (ix, iy), t = self._drag_point(gesture, dx, dy)
        self.editor.release(ix, iy, self._shift(gesture), CROP_SNAP / t.scale,
                            pressure=self._pressure(gesture))
        self._drag_start = None
        self._drag_transform = None

    def _on_click_pressed(self, gesture, n_press, x, y):
        if n_press != 2:
            return
        t = self._current_transform()
        ix, iy = t.to_image(x, y)
        res = self.editor.double_click(ix, iy, self._tol(t))
        if isinstance(res, tuple) and res[0] == 'edit-text':
            GLib.idle_add(self._open_text_editor, res[1], True)

    def _on_motion(self, _ctrl, x, y):
        if self.editor.dragging:
            return
        t = self._current_transform()
        ix, iy = t.to_image(x, y)
        self.area.set_cursor_from_name(self.editor.cursor_at(ix, iy, self._tol(t)))

    # ------------------------------------------------------------ keyboard
    def _on_key_pressed(self, _ctrl, keyval, _keycode, state):
        # A popover's key events bubble through this capture controller: leave
        # Esc / Enter / Backspace to the popover's own widgets.
        if self.text_pop.get_visible() or any(p.get_visible() for p in self._menu_pops):
            return False
        ed = self.editor
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        if keyval in (Gdk.KEY_Shift_L, Gdk.KEY_Shift_R):
            self._reapply_shift(True)
            return False
        if ctrl and keyval in (Gdk.KEY_z, Gdk.KEY_Z):
            if shift:
                ed.redo()
            else:
                ed.undo()
            return True
        if ctrl and keyval in (Gdk.KEY_y, Gdk.KEY_Y):
            ed.redo()
            return True
        if ctrl:
            return False
        if keyval == Gdk.KEY_Escape:
            return ed.escape() is not None
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            return ed.enter() is not None
        if keyval in (Gdk.KEY_Delete, Gdk.KEY_BackSpace, Gdk.KEY_KP_Delete):
            return ed.delete_selected()
        step = 10 if shift else 1
        nudges = {Gdk.KEY_Left: (-step, 0), Gdk.KEY_Right: (step, 0),
                  Gdk.KEY_Up: (0, -step), Gdk.KEY_Down: (0, step),
                  Gdk.KEY_KP_Left: (-step, 0), Gdk.KEY_KP_Right: (step, 0),
                  Gdk.KEY_KP_Up: (0, -step), Gdk.KEY_KP_Down: (0, step)}
        if keyval in nudges and ed.selected_shape is not None and not ed.cropping:
            return ed.nudge(*nudges[keyval])
        return False

    def _on_key_released(self, _ctrl, keyval, _keycode, _state):
        if keyval in (Gdk.KEY_Shift_L, Gdk.KEY_Shift_R):
            self._reapply_shift(False)

    def _reapply_shift(self, shift):
        t = self._drag_transform
        if t is not None and self.editor.dragging:
            self.editor.reapply_modifiers(shift, CROP_SNAP / t.scale)

    # ------------------------------------------------------------ text
    def _open_text_editor(self, index, begin):
        ed = self.editor
        ed.end_drag()
        self._drag_start = None
        self._drag_transform = None
        if begin:
            if ed.begin_text_edit(index) is None:
                return False
        if not ed.editing_text:
            return False
        shape = ed.doc.shapes[index]
        self._text_index = index
        t = self._current_transform()
        x0, y0, x1, y1 = shape.bounds()
        wx0, wy0 = t.to_widget(x0, y0)
        wx1, wy1 = t.to_widget(x1, y1)
        rect = Gdk.Rectangle()
        rect.x, rect.y = int(wx0), int(wy0)
        rect.width, rect.height = max(1, int(wx1 - wx0)), max(1, int(wy1 - wy0))
        self.text_pop.set_pointing_to(rect)
        self._syncing = True
        self.text_entry.set_text(shape.text)
        self._syncing = False
        self.text_pop.popup()
        self.text_entry.grab_focus()
        self.text_entry.set_position(-1)
        return False

    def _on_text_changed(self, entry):
        if self._syncing or self._text_index is None or not self.editor.editing_text:
            return
        shapes = self.editor.doc.shapes
        if self._text_index < len(shapes) and isinstance(shapes[self._text_index], TextShape):
            s = shapes[self._text_index]
            s.text = entry.get_text()
            s.ext_w = s.ext_h = 0.0
            self.area.queue_draw()

    def _on_text_closed(self, _pop):
        if self.editor.editing_text:
            self.editor.finish_text(self.text_entry.get_text())
        self._text_index = None
        self.area.grab_focus()

    # ------------------------------------------------------------ drawing
    def _base_layer(self, cr, w, h, t, vis):
        """Shadow + checkerboard + scaled image at device resolution, cached
        so drags only redraw the annotations."""
        xx, _yx, _xy, yy, _x0, _y0 = cr.get_matrix()
        key = (w, h, xx, yy, t.scale, t.ox, t.oy, t.src_x, t.src_y,
               self.editor.doc.rotation, vis.as_tuple())
        if self._base_cache is not None and self._base_cache[0] == key:
            return self._base_cache[1]
        pw, ph = int(math.ceil(w * xx)), int(math.ceil(h * yy))
        layer = cairo.ImageSurface(cairo.FORMAT_ARGB32, pw, ph)
        lc = cairo.Context(layer)
        lc.scale(xx, yy)
        wx0, wy0 = t.to_widget(vis.x, vis.y)
        ww, wh = vis.w * t.scale, vis.h * t.scale
        lc.rectangle(wx0 + 1, wy0 + 2, ww, wh)
        lc.set_source_rgba(0, 0, 0, 0.25)
        lc.fill()
        lc.rectangle(wx0, wy0, ww, wh)
        lc.set_source(self._checker)
        lc.fill()
        lc.rectangle(wx0, wy0, ww, wh)
        lc.clip()
        lc.translate(t.ox, t.oy)
        lc.scale(t.scale, t.scale)
        lc.translate(-t.src_x, -t.src_y)
        render.draw_base(lc, self.editor.doc, self.surface,
                         cairo.FILTER_GOOD if t.scale * xx < 1 else cairo.FILTER_NEAREST)
        del lc
        self._base_cache = (key, layer)
        return layer

    def _draw(self, cr, w, h):
        ed = self.editor
        t = self._drag_transform or self._current_transform()
        self._transform = t
        vis = ed.view_rect()
        wx0, wy0 = t.to_widget(vis.x, vis.y)
        ww, wh = vis.w * t.scale, vis.h * t.scale

        layer = self._base_layer(cr, w, h, t, vis)
        cr.save()
        cr.identity_matrix()
        cr.set_source_surface(layer, 0, 0)
        cr.paint()
        cr.restore()

        cr.save()
        cr.rectangle(wx0, wy0, ww, wh)
        cr.clip()
        cr.translate(t.ox, t.oy)
        cr.scale(t.scale, t.scale)
        cr.translate(-t.src_x, -t.src_y)
        caret = self._text_index if ed.editing_text else None
        render.draw_shapes(cr, ed.doc, self.surface, caret_index=caret)
        cr.restore()

        if ed.cropping:
            self._draw_crop(cr, t, wx0, wy0, ww, wh)
        else:
            self._draw_selection(cr, t)

    def _handle(self, cr, x, y, color=(1, 1, 1), border=ACCENT, r=HANDLE_RADIUS):
        cr.arc(x, y, r, 0, 2 * math.pi)
        cr.set_source_rgb(*color)
        cr.fill_preserve()
        cr.set_line_width(1.5)
        cr.set_source_rgb(*border)
        cr.stroke()

    def _draw_selection(self, cr, t):
        ed = self.editor
        shape = ed.selected_shape
        if shape is None:
            return
        x0, y0, x1, y1 = shape.bounds()
        a = t.to_widget(x0, y0)
        b = t.to_widget(x1, y1)
        cr.save()
        cr.set_line_width(1)
        cr.set_dash([4, 3])
        cr.set_source_rgba(*ACCENT, 0.9)
        pad = 4
        cr.rectangle(round(a[0]) - pad + 0.5, round(a[1]) - pad + 0.5,
                     round(b[0] - a[0]) + 2 * pad, round(b[1] - a[1]) + 2 * pad)
        cr.stroke()
        cr.restore()
        for name, (hx, hy) in shape.handles():
            wx, wy = t.to_widget(hx, hy)
            if name in GREEN_HANDLES:
                self._handle(cr, wx, wy, MID_GREEN, (1, 1, 1))
            else:
                self._handle(cr, wx, wy)

    def _draw_crop(self, cr, t, wx0, wy0, ww, wh):
        r = self.editor.crop.rect
        ax, ay = t.to_widget(r.x, r.y)
        bx, by = t.to_widget(r.right, r.bottom)
        # dim everything outside the frame
        cr.save()
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.rectangle(wx0, wy0, ww, wh)
        cr.rectangle(ax, ay, bx - ax, by - ay)
        cr.set_source_rgba(0, 0, 0, 0.55)
        cr.fill()
        cr.restore()
        # rule-of-thirds guides while dragging
        if self.editor.crop.dragging:
            cr.save()
            cr.set_line_width(1)
            cr.set_source_rgba(1, 1, 1, 0.45)
            for i in (1, 2):
                gx = ax + (bx - ax) * i / 3
                gy = ay + (by - ay) * i / 3
                cr.move_to(gx, ay); cr.line_to(gx, by)
                cr.move_to(ax, gy); cr.line_to(bx, gy)
            cr.stroke()
            cr.restore()
        # frame
        cr.save()
        cr.set_line_width(3)
        cr.set_source_rgba(0, 0, 0, 0.5)
        cr.rectangle(ax, ay, bx - ax, by - ay)
        cr.stroke()
        cr.set_line_width(1.5)
        cr.set_source_rgb(1, 1, 1)
        cr.rectangle(ax, ay, bx - ax, by - ay)
        cr.stroke()
        cr.restore()
        for _name, (hx, hy) in self.editor.crop.handle_positions():
            wx, wy = t.to_widget(hx, hy)
            self._handle(cr, wx, wy, (1, 1, 1), (0.2, 0.2, 0.2), HANDLE_RADIUS + 1)
        # pixel size label
        label = '%d × %d' % (r.w, r.h)
        cr.save()
        cr.select_font_face('Sans', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(12)
        ext = cr.text_extents(label)
        pw, ph = ext.x_advance + 16, 22
        lx = (ax + bx) / 2 - pw / 2
        ly = by + 10
        if ly + ph > self.area.get_height() - 2:
            ly = by - ph - 10
        lx = max(2, min(lx, self.area.get_width() - pw - 2))
        render._rounded_rect(cr, lx, ly, pw, ph, ph / 2)
        cr.set_source_rgba(0, 0, 0, 0.75)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.move_to(lx + 8, ly + ph / 2 - ext.height / 2 - ext.y_bearing)
        cr.show_text(label)
        cr.restore()

    # ------------------------------------------------------------ share
    def _on_share(self, _btn, key, pop):
        pop.popdown()
        if self.text_pop.get_visible():
            self.text_pop.popdown()
        self.editor.finish_text_if_editing()
        if key == 'copy':
            self.share_copy()
        elif key == 'show':
            self.share_show_in_files()
        elif key == 'openwith':
            self.share_open_with()

    def _render_png(self):
        doc = self.editor.doc
        if self.editor.cropping:
            # share what the crop frame shows, without applying it
            saved = doc.crop
            doc.crop = self.editor.crop.rect
            try:
                target = render.render_output(doc, self.surface)
            finally:
                doc.crop = saved
        else:
            target = render.render_output(doc, self.surface)
        import io
        buf = io.BytesIO()
        target.write_to_png(buf)
        return buf.getvalue()

    def share_copy(self):
        """Copy the image as it looks now (with the markup) to the clipboard."""
        data = GLib.Bytes.new(self._render_png())
        texture = Gdk.Texture.new_from_bytes(data)
        provider = Gdk.ContentProvider.new_union([
            Gdk.ContentProvider.new_for_bytes('image/png', data),
            Gdk.ContentProvider.new_for_value(texture)])
        self.get_clipboard().set_content(provider)
        self._toast('Copied')
        return True

    def _shared_file(self):
        """The file to hand to other apps: the original, or a rendered copy
        with the same name when there are unsaved edits."""
        if not self.editor.dirty and not self.editor.cropping:
            return self.path
        base = os.path.join(GLib.get_user_runtime_dir(), 'macshot', 'share')
        os.makedirs(base, exist_ok=True)
        _prune_old(base, SHARE_KEEP_S)
        name = os.path.splitext(os.path.basename(self._title_name))[0] + '.png'
        dest = os.path.join(base, name)
        with open(dest, 'wb') as f:
            f.write(self._render_png())
        self._share_tmp = dest
        return dest

    def share_show_in_files(self):
        uri = Gio.File.new_for_path(self.path).get_uri()

        def fallback():
            try:
                Gtk.FileLauncher.new(Gio.File.new_for_path(self.path)).open_containing_folder(
                    self, None, None)
            except Exception as e:  # noqa: BLE001
                print('macshot markup: show in files failed: %s' % e)

        def done(conn, res):
            try:
                conn.call_finish(res)
            except GLib.Error as e:
                print('macshot markup: FileManager1.ShowItems failed: %s' % e.message)
                fallback()
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            fallback()
            return
        bus.call('org.freedesktop.FileManager1', '/org/freedesktop/FileManager1',
                 'org.freedesktop.FileManager1', 'ShowItems',
                 GLib.Variant('(ass)', ([uri], '')), None, Gio.DBusCallFlags.NONE, 5000,
                 None, done)

    def share_open_with(self):
        """Pick an app for the image: the OpenURI portal with ask=true (via
        Gtk.FileLauncher always-ask), or Gtk's app chooser without a portal."""
        path = self._shared_file()
        gfile = Gio.File.new_for_path(path)
        launcher = Gtk.FileLauncher.new(gfile)
        launcher.set_always_ask(True)

        def done(lnch, res):
            try:
                lnch.launch_finish(res)
            except GLib.Error as e:
                if not e.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED) and \
                        not e.matches(Gtk.dialog_error_quark(), Gtk.DialogError.CANCELLED):
                    print('macshot markup: open with (portal) failed: %s' % e.message)
                    self._app_chooser(gfile)
        launcher.launch(self, None, done)

    def _app_chooser(self, gfile):
        try:
            dlg = Gtk.AppChooserDialog.new(self, Gtk.DialogFlags.MODAL, gfile)
        except Exception as e:  # noqa: BLE001
            self._error('Could not open the image', str(e))
            return

        def on_response(d, response):
            info = d.get_app_info() if response == Gtk.ResponseType.OK else None
            d.destroy()
            if info is not None:
                try:
                    info.launch([gfile], None)
                except GLib.Error as e:
                    self._error('Could not open the image', e.message)
        dlg.connect('response', on_response)
        dlg.present()

    def _toast(self, text):
        self.title_widget.set_subtitle(text)
        GLib.timeout_add(1200, lambda: (self._finished or self._on_editor_changed(), False)[1])

    # ------------------------------------------------------------ actions
    def _do_done(self):
        if self.text_pop.get_visible():
            self.text_pop.popdown()
        self.editor.prepare_done()
        if self.editor.dirty:
            try:
                render.save(self.editor.doc, self.surface, self.path)
            except Exception as e:  # noqa: BLE001
                self._error('Could not save the image', str(e))
                return
        self._finish(True)

    def _do_delete(self):
        gfile = Gio.File.new_for_path(self.path)

        def trashed(f, res):
            try:
                f.trash_finish(res)
            except GLib.Error as e:
                self._offer_permanent_delete(f, e.message)
                return
            self._finish(False)
        gfile.trash_async(GLib.PRIORITY_DEFAULT, None, trashed)

    def _offer_permanent_delete(self, gfile, message):
        dlg = Adw.AlertDialog(heading='Can’t Move to Trash',
                              body='%s\n\nDelete the file permanently?' % message)
        dlg.add_response('cancel', 'Cancel')
        dlg.add_response('delete', 'Delete Permanently')
        dlg.set_response_appearance('delete', Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response('cancel')
        dlg.set_close_response('cancel')

        def on_response(_d, response):
            if response != 'delete':
                return
            try:
                gfile.delete(None)
            except GLib.Error as e:
                self._error('Could not delete the file', e.message)
                return
            self._finish(False)
        dlg.connect('response', on_response)
        dlg.present(self)

    def _error(self, heading, body):
        dlg = Adw.AlertDialog(heading=heading, body=body)
        dlg.add_response('ok', 'OK')
        dlg.present(self)

    def _on_close_request(self, _win):
        if self._allow_close:
            return False
        if self.text_pop.get_visible():
            self.text_pop.popdown()
        # an open crop session is not an edit yet; it is kept if the user
        # picks Cancel, applied by Keep Edits (Done), dropped by Discard
        if not self.editor.dirty:
            self._finish(False, close=False)
            return False
        dlg = Adw.AlertDialog(heading='Keep Your Edits?',
                              body='Your markup changes haven’t been saved to the image.')
        dlg.add_response('cancel', 'Cancel')
        dlg.add_response('discard', 'Discard')
        dlg.add_response('keep', 'Keep Edits')
        dlg.set_response_appearance('discard', Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_response_appearance('keep', Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response('keep')
        dlg.set_close_response('cancel')

        def on_response(_d, response):
            if response == 'keep':
                self._do_done()
            elif response == 'discard':
                self._finish(False)
        dlg.connect('response', on_response)
        dlg.present(self)
        return True

    def _finish(self, saved, close=True):
        if self._finished:
            return
        self._finished = True
        self._allow_close = True
        for pop in (self.text_pop, self.sketch_pop):
            if pop.get_parent() is not None:
                pop.unparent()
        if close:
            self.close()
        cb, self._on_done = self._on_done, None
        if cb is not None:
            try:
                cb(saved)
            except Exception as e:  # noqa: BLE001
                print('macshot markup: on_done failed: %s' % e)
