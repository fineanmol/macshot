"""Pure Markup interaction controller (no Gtk).

Turns pointer / keyboard intents (in image pixels) into Document edits with
undo. The Gtk window only converts widget coordinates and draws.
"""

import copy

from .model import (BoxShape, BubbleShape, CropSession, Document, FreehandShape,
                    HighlighterShape, History, LineShape, LoupeShape, OvalShape,
                    PolygonShape, Rect, RectShape, RoundRectShape, SpotlightShape,
                    StarShape, TextShape, DEFAULT_STROKE, POLY_MAX, POLY_MIN,
                    STAR_MAX, STAR_MIN, constrain_45,
                    constrain_square, dist, highlighter_width)
from .recognize import recognize

TOOLS = ('select', 'crop', 'arrow', 'line', 'rect', 'oval', 'text', 'highlighter',
         'roundrect', 'bubble', 'star', 'polygon', 'spotlight', 'loupe', 'sketch', 'draw')
DRAW_TOOLS = TOOLS[2:]
BOX_TOOLS = {'rect': RectShape, 'oval': OvalShape, 'roundrect': RoundRectShape,
             'bubble': BubbleShape, 'star': StarShape, 'polygon': PolygonShape,
             'spotlight': SpotlightShape}
OVERLAY_TOOLS = ('loupe', 'spotlight')
GREEN_HANDLES = ('mid', 'radius', 'points', 'sides', 'tail', 'mag')
TEXT_FLAGS = ('bold', 'italic', 'underline')
ALIGNS = ('left', 'center', 'right')

CROP_CURSORS = {'nw': 'nw-resize', 'n': 'n-resize', 'ne': 'ne-resize',
                'e': 'e-resize', 'se': 'se-resize', 's': 's-resize',
                'sw': 'sw-resize', 'w': 'w-resize', 'move': 'move'}


class Editor:
    def __init__(self, width, height):
        self.doc = Document(width, height)
        self.history = History()
        self.initial = self.doc.snapshot()
        self.tool = 'select'
        self.stroke = DEFAULT_STROKE
        self.fill = None
        self.line_width = 4.0
        self.text_size = 24.0
        self.dash = False
        self.shadow = False
        self.arrow_start = False      # arrowheads of the Arrow tool
        self.arrow_end = True
        self.text_font = 'Sans'
        self.text_bold = True
        self.text_italic = False
        self.text_underline = False
        self.text_align = 'left'
        self.sketch_choice = None     # {'index', 'original', 'shape'} after a recognised Sketch
        self.selected = None          # index into doc.shapes
        self.crop = None              # CropSession while the crop tool is active
        self._drag = None             # dict describing the drag in progress
        self._text = None             # (index, state before) while editing text
        self._coalesce = None         # key of the last coalescing style change
        self.listeners = []

    # ------------------------------------------------------------------ util
    def _changed(self):
        for cb in list(self.listeners):
            cb()

    def _push(self, before):
        """Record `before` for undo if the document changed since."""
        if self.doc.snapshot() != before:
            self.history.push(before)
            self._coalesce = None
            return True
        return False

    @property
    def dirty(self):
        return self.doc.snapshot() != self.initial

    @property
    def selected_shape(self):
        if self.selected is not None and 0 <= self.selected < len(self.doc.shapes):
            return self.doc.shapes[self.selected]
        return None

    @property
    def cropping(self):
        return self.crop is not None

    @property
    def editing_text(self):
        return self._text is not None

    def view_rect(self):
        """The part of the (rotated) image shown: whole image while cropping."""
        if self.crop is not None:
            w, h = self.doc.size
            return Rect(0, 0, w, h)
        return self.doc.output_rect

    # ----------------------------------------------------------------- tools
    def set_tool(self, tool):
        if tool not in TOOLS:
            raise ValueError(tool)
        if tool == 'crop':
            self.begin_crop()
            return
        if self.crop is not None:
            self.cancel_crop()
        self.tool = tool
        self._changed()

    def begin_crop(self):
        if self.crop is not None:
            return
        self.finish_text_if_editing()
        w, h = self.doc.size
        self.crop = CropSession(w, h, self.doc.crop)
        self.tool = 'crop'
        self._drag = None
        self._changed()

    def apply_crop(self):
        if self.crop is None:
            return
        before = self.doc.snapshot()
        self.doc.set_crop(self.crop.rect)
        self.crop = None
        self._drag = None
        self.tool = 'select'
        self._push(before)
        self._changed()

    def cancel_crop(self):
        if self.crop is None:
            return
        self.crop = None
        self.tool = 'select'
        self._drag = None
        self._changed()

    def toggle_crop(self):
        if self.crop is None:
            self.begin_crop()
        else:
            self.apply_crop()

    # -------------------------------------------------------------- commands
    def undo(self):
        if self._drag is not None:
            return False
        if self.crop is not None:
            self.cancel_crop()
            return True
        self.finish_text_if_editing()
        state = self.history.undo(self.doc.snapshot())
        if state is None:
            return False
        self.doc.restore(state)
        self.selected = None
        self._coalesce = None
        self.sketch_choice = None
        self._changed()
        return True

    def redo(self):
        if self._drag is not None or self.crop is not None:
            return False
        self.finish_text_if_editing()
        state = self.history.redo(self.doc.snapshot())
        if state is None:
            return False
        self.doc.restore(state)
        self.selected = None
        self._coalesce = None
        self.sketch_choice = None
        self._changed()
        return True

    def revert(self):
        self.cancel_crop()
        self.finish_text_if_editing()
        before = self.doc.snapshot()
        self.doc.restore(self.initial)
        self.selected = None
        self._push(before)
        self._changed()

    def rotate(self, cw=True):
        self.finish_text_if_editing()
        before = self.doc.snapshot()
        self.doc.rotate(cw)
        if self.crop is not None:
            self.crop.rotate(cw)
        self._push(before)
        self._changed()

    def delete_selected(self):
        if self.selected_shape is None:
            return False
        before = self.doc.snapshot()
        del self.doc.shapes[self.selected]
        self.selected = None
        self._push(before)
        self._changed()
        return True

    def deselect(self):
        if self.selected is not None:
            self.selected = None
            self._changed()

    def _restyle(self, key, fn):
        shape = self.selected_shape
        if shape is None:
            return
        before = self.doc.snapshot()
        fn(shape)
        if self.doc.snapshot() == before:
            return
        ckey = (key, self.selected)
        if ckey != self._coalesce:
            self.history.push(before)
        self._coalesce = ckey

    def set_stroke(self, color):
        self.stroke = tuple(color)
        self._restyle('stroke', lambda s: setattr(s, 'stroke', tuple(color)))
        self._changed()

    def set_fill(self, color):
        self.fill = tuple(color) if color is not None else None

        def apply(s):
            if s.has_fill:
                s.fill = self.fill
        self._restyle('fill', apply)
        self._changed()

    def set_line_width(self, width):
        self.line_width = float(width)

        def apply(s):
            if isinstance(s, HighlighterShape):
                s.width = highlighter_width(self.line_width)
            elif not isinstance(s, TextShape):
                s.width = self.line_width
        self._restyle('width', apply)
        self._changed()

    def set_dash(self, dashed):
        self.dash = bool(dashed)

        def apply(s):
            if not isinstance(s, (TextShape, SpotlightShape)):
                s.dash = self.dash
        self._restyle('dash', apply)
        self._changed()

    def set_shadow(self, on):
        self.shadow = bool(on)

        def apply(s):
            if not isinstance(s, SpotlightShape):
                s.shadow = self.shadow
        self._restyle('shadow', apply)
        self._changed()

    def set_arrowheads(self, start, end):
        """Arrowheads for the selected line / arrow and for new arrows."""
        self.arrow_start, self.arrow_end = bool(start), bool(end)

        def apply(s):
            if isinstance(s, LineShape):
                s.arrow_start, s.arrow = self.arrow_start, self.arrow_end
        self._restyle('heads', apply)
        self._changed()

    def _restyle_text(self, key, attr, value):
        def apply(s):
            if isinstance(s, TextShape):
                setattr(s, attr, value)
                s.ext_w = s.ext_h = 0.0
        self._restyle(key, apply)
        self._changed()

    def set_text_font(self, family, size=None):
        if family:
            self.text_font = str(family)
        if size is not None and size > 0:
            self.text_size = float(size)

        def apply(s):
            if isinstance(s, TextShape):
                s.font = self.text_font
                s.size = self.text_size
                s.ext_w = s.ext_h = 0.0
        self._restyle('font', apply)
        self._changed()

    def set_text_flag(self, flag, value):
        if flag not in TEXT_FLAGS:
            raise ValueError(flag)
        setattr(self, 'text_' + flag, bool(value))
        self._restyle_text(flag, flag, bool(value))

    def set_text_align(self, align):
        if align not in ALIGNS:
            raise ValueError(align)
        self.text_align = align
        self._restyle_text('align', 'align', align)

    def nudge(self, dx, dy):
        """Arrow keys: move the selected shape; repeated nudges are one undo step."""
        shape = self.selected_shape
        if shape is None or self.crop is not None or self._drag is not None:
            return False
        self._restyle('nudge', lambda s: s.move_from(copy.deepcopy(s), dx, dy))
        self._changed()
        return True

    # ---------------------------------------------------------------- sketch
    def _shape_from_recognition(self, res, like):
        st = dict(stroke=like.stroke, width=like.width, dash=like.dash, shadow=like.shadow)
        kind = res[0]
        if kind in ('line', 'arrow'):
            x1, y1, x2, y2 = res[1]
            return LineShape(x1=x1, y1=y1, x2=x2, y2=y2, arrow=kind == 'arrow', **st)
        x0, y0, x1, y1 = res[1]
        box = dict(x0=x0, y0=y0, x1=x1, y1=y1, fill=self.fill, **st)
        if kind == 'rect':
            return RectShape(**box)
        if kind == 'oval':
            return OvalShape(**box)
        if kind == 'star':
            return StarShape(points=max(STAR_MIN, min(STAR_MAX, res[2])), **box)
        if kind == 'polygon':
            return PolygonShape(sides=max(POLY_MIN, min(POLY_MAX, res[2])), **box)
        return None

    def use_sketch_original(self):
        """Swap the recognised shape back for the original stroke (undoable)."""
        ch = self.sketch_choice
        self.sketch_choice = None
        if ch is None:
            return False
        i = ch['index']
        if i >= len(self.doc.shapes) or self.doc.shapes[i] is not ch['shape']:
            return False
        before = self.doc.snapshot()
        self.doc.shapes[i] = ch['original']
        self.selected = i
        self._push(before)
        self._changed()
        return True

    def dismiss_sketch_choice(self):
        if self.sketch_choice is not None:
            self.sketch_choice = None
            self._changed()

    def set_text_size(self, size):
        self.text_size = float(size)

        def apply(s):
            if isinstance(s, TextShape):
                s.size = self.text_size
                s.ext_w = s.ext_h = 0.0
        self._restyle('size', apply)
        self._changed()

    # ------------------------------------------------------------------ text
    def begin_text(self, x, y):
        """Create an empty text box at (x, y) and start editing it."""
        self.finish_text_if_editing()
        before = self.doc.snapshot()
        shape = TextShape(stroke=self.stroke, width=self.line_width, x=x, y=y,
                          text='', size=self.text_size, fill=self.fill,
                          font=self.text_font, bold=self.text_bold,
                          italic=self.text_italic, underline=self.text_underline,
                          align=self.text_align)
        self.doc.shapes.append(shape)
        self.selected = len(self.doc.shapes) - 1
        self._text = (self.selected, before)
        self._changed()
        return self.selected

    def begin_text_edit(self, index):
        self.finish_text_if_editing()
        if not isinstance(self.doc.shapes[index], TextShape):
            return None
        self.selected = index
        self._text = (index, self.doc.snapshot())
        self._changed()
        return index

    def finish_text(self, text):
        if self._text is None:
            return
        index, before = self._text
        self._text = None
        shape = self.doc.shapes[index] if index < len(self.doc.shapes) else None
        if isinstance(shape, TextShape):
            if text.strip():
                shape.text = text
                shape.ext_w = shape.ext_h = 0.0
            else:
                del self.doc.shapes[index]
                self.selected = None
        self._push(before)
        self._changed()

    def finish_text_if_editing(self):
        if self._text is not None:
            index = self._text[0]
            shape = self.doc.shapes[index] if index < len(self.doc.shapes) else None
            self.finish_text(shape.text if isinstance(shape, TextShape) else '')

    # --------------------------------------------------------------- pointer
    def _in_view(self, x, y, tol):
        r = self.view_rect()
        return r.x - tol <= x <= r.right + tol and r.y - tol <= y <= r.bottom + tol

    def press(self, x, y, tol, shift=False, alt=False, pressure=None):
        """Pointer pressed at image (x, y). Returns None, or
        ('edit-text', index) when the UI should open the text editor.
        ``alt`` (macOS Option) on a shape drags a duplicate of it."""
        self._drag = None
        self.sketch_choice = None
        if self.crop is not None:
            handle = self.crop.handle_at(x, y, tol)
            if handle is not None:
                self.crop.begin(handle, x, y)
                self._drag = {'kind': 'crop'}
            return None

        self.finish_text_if_editing()
        shape = self.selected_shape
        if shape is not None:
            handle = shape.handle_at(x, y, tol)
            if handle is not None:
                self._drag = {'kind': 'handle', 'name': handle, 'start': copy.deepcopy(shape),
                              'before': self.doc.snapshot()}
                return None

        idx = self.doc.hit_test(x, y, tol) if self._in_view(x, y, 0) else None
        # a Loupe or Highlight is placed over other shapes, not on top of them
        if idx is not None and self.tool in OVERLAY_TOOLS and not alt:
            idx = None
        if idx is not None:
            before = self.doc.snapshot()
            if alt:
                self.doc.shapes.append(copy.deepcopy(self.doc.shapes[idx]))
                idx = len(self.doc.shapes) - 1
            if self.selected != idx or alt:
                self.selected = idx
                self._changed()
            self._drag = {'kind': 'move', 'start': copy.deepcopy(self.doc.shapes[idx]),
                          'origin': (x, y), 'before': before}
            return None

        if self.tool == 'select' or not self._in_view(x, y, 0):
            self.deselect()
            return None

        if self.tool == 'text':
            return ('edit-text', self.begin_text(x, y))

        before = self.doc.snapshot()
        st = dict(stroke=self.stroke, width=self.line_width, dash=self.dash, shadow=self.shadow)
        if self.tool in ('arrow', 'line'):
            arrow = self.tool == 'arrow'
            shape = LineShape(x1=x, y1=y, x2=x, y2=y, arrow=arrow and self.arrow_end,
                              arrow_start=arrow and self.arrow_start, **st)
            if arrow and not (shape.arrow or shape.arrow_start):
                shape.arrow = True
        elif self.tool in BOX_TOOLS:
            cls = BOX_TOOLS[self.tool]
            if cls is SpotlightShape:
                st.update(dash=False, shadow=False)
            shape = cls(x0=x, y0=y, x1=x, y1=y, **st)
            if cls.has_fill:
                shape.fill = self.fill
        elif self.tool == 'loupe':
            shape = LoupeShape(cx=x, cy=y, r=0.0, **st)
        elif self.tool in ('sketch', 'draw'):
            shape = FreehandShape(points=[(x, y)],
                                  pressures=None if pressure is None else [pressure], **st)
        elif self.tool == 'highlighter':
            shape = HighlighterShape(stroke=self.stroke,
                                     width=highlighter_width(self.line_width),
                                     points=[(x, y)])
        else:
            return None
        self.doc.shapes.append(shape)
        self.selected = len(self.doc.shapes) - 1
        self._drag = {'kind': 'new', 'origin': (x, y), 'before': before,
                      'sketch': self.tool == 'sketch'}
        self._changed()
        return None

    def motion(self, x, y, shift=False, snap=0.0, pressure=None):
        """Pointer dragged to (x, y) with the button held."""
        d = self._drag
        if d is None:
            return
        d['last'] = (x, y)
        d['pressure'] = pressure
        kind = d['kind']
        if kind == 'crop':
            if self.crop is None:
                self._drag = None
                return
            self.crop.update(x, y, keep_aspect=shift, snap=snap)
        elif kind == 'handle':
            self.selected_shape.drag_handle(d['start'], d['name'], x, y, constrain=shift)
        elif kind == 'move':
            ox, oy = d['origin']
            dx, dy = x - ox, y - oy
            if shift:   # constrain the move to an axis
                if abs(dx) > abs(dy):
                    dy = 0
                else:
                    dx = 0
            self.selected_shape.move_from(d['start'], dx, dy)
        elif kind == 'new':
            self._update_new(self.selected_shape, d['origin'], x, y, shift, pressure)
        self._changed()

    def _update_new(self, shape, origin, x, y, shift, pressure=None):
        ox, oy = origin
        if isinstance(shape, LineShape):
            if shift:
                x, y = constrain_45(ox, oy, x, y)
            shape.x2, shape.y2 = x, y
        elif isinstance(shape, BoxShape):
            if shift:
                x, y = constrain_square(ox, oy, x, y)
            shape.x0, shape.y0, shape.x1, shape.y1 = ox, oy, x, y
            shape.normalise()
        elif isinstance(shape, LoupeShape):
            shape.r = dist(ox, oy, x, y)
        elif isinstance(shape, FreehandShape):
            lx, ly = shape.points[-1]
            if dist(lx, ly, x, y) >= 0.75:
                shape.points.append((x, y))
                if shape.pressures is not None:
                    shape.pressures.append(shape.pressures[-1] if pressure is None else pressure)
        elif isinstance(shape, HighlighterShape):
            if shift:
                shape.points = [(ox, oy), constrain_45(ox, oy, x, y)]
            else:
                lx, ly = shape.points[-1]
                if dist(lx, ly, x, y) >= 0.75:
                    shape.points.append((x, y))

    def release(self, x, y, shift=False, snap=0.0, pressure=None):
        d = self._drag
        if d is None:
            return
        if (x, y) != d.get('last'):
            self.motion(x, y, shift, snap, pressure)
        self._finish_drag()

    def end_drag(self):
        """Finish a drag whose release never arrived (gesture cancelled)."""
        if self._drag is not None:
            self._finish_drag()

    def _finish_drag(self):
        d, self._drag = self._drag, None
        if d is None:       # the drag was dropped mid-way (crop applied / cancelled)
            self._changed()
            return
        kind = d['kind']
        if kind == 'crop':
            if self.crop is not None:
                self.crop.end()
        elif kind == 'new':
            shape = self.selected_shape
            if shape is None or shape.is_degenerate():
                self.doc.restore(d['before'])
                self.selected = None
            else:
                if d.get('sketch') and isinstance(shape, FreehandShape):
                    res = recognize(shape.points)
                    clean = self._shape_from_recognition(res, shape) if res else None
                    if clean is not None and not clean.is_degenerate():
                        self.doc.shapes[self.selected] = clean
                        self.sketch_choice = {'index': self.selected, 'original': shape,
                                              'shape': clean, 'kind': res[0]}
                self._push(d['before'])
        else:
            self._push(d['before'])
        self._changed()

    def reapply_modifiers(self, shift, snap=0.0):
        """Shift pressed/released mid-drag: recompute at the last point."""
        d = self._drag
        if d is not None and 'last' in d:
            self.motion(*d['last'], shift=shift, snap=snap, pressure=d.get('pressure'))

    @property
    def dragging(self):
        return self._drag is not None

    def double_click(self, x, y, tol):
        """Returns 'crop-applied', ('edit-text', index) or None."""
        if self.crop is not None:
            if self.crop.handle_at(x, y, tol) == 'move':
                self.apply_crop()
                return 'crop-applied'
            return None
        idx = self.doc.hit_test(x, y, tol)
        if idx is not None and isinstance(self.doc.shapes[idx], TextShape):
            # the UI calls begin_text_edit(idx) once the click sequence is over
            return ('edit-text', idx)
        return None

    def cursor_at(self, x, y, tol):
        """Cursor name for hovering at (x, y)."""
        if self.crop is not None:
            h = self.crop.handle_at(x, y, tol)
            return CROP_CURSORS.get(h, 'default')
        shape = self.selected_shape
        if shape is not None:
            h = shape.handle_at(x, y, tol)
            if h is not None:
                return 'pointer' if h in ('p1', 'p2', 'size') + GREEN_HANDLES else (
                    CROP_CURSORS.get(h, 'pointer'))
        if self._in_view(x, y, 0) and self.doc.hit_test(x, y, tol) is not None:
            return 'move'
        if self.tool == 'text':
            return 'text'
        if self.tool in DRAW_TOOLS:
            return 'crosshair'
        return 'default'

    # --------------------------------------------------------------- keyboard
    def escape(self):
        """Esc: cancel crop only; otherwise deselect, then leave the tool."""
        if self.crop is not None:
            self.cancel_crop()
            return 'crop-cancelled'
        if self.selected is not None:
            self.deselect()
            return 'deselected'
        if self.tool != 'select':
            self.set_tool('select')
            return 'tool-reset'
        return None

    def enter(self):
        if self.crop is not None:
            self.apply_crop()
            return 'crop-applied'
        return None

    def prepare_done(self):
        """Commit pending crop / text before rendering the final image."""
        if self.crop is not None:
            self.apply_crop()
        self.finish_text_if_editing()
