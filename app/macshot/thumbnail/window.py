"""The floating thumbnail window and its controller (GTK 4 + libadwaita).

One ``ThumbnailController`` per capture binds a ``PendingCapture`` (pure state machine) to an
undecorated ``Gtk.Window`` titled ``macshot-thumbnail-<n>``. The extension's thumbnailPlacer moves
the window to the bottom-right of the capture's monitor once ``ThumbnailWindowReady`` is emitted.
"""

import os

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('Graphene', '1.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, GObject, Graphene, Gtk

from . import files, geometry, media, state

PREVIEW_OVERSAMPLE = 2  # decode the preview at 2× so it stays sharp on HiDPI displays

CSS = """
window.macshot-thumbnail,
window.macshot-thumbnail.background {
  background: none;
  box-shadow: none;
}
.macshot-card {
  background-color: #1e1e1e;
  border-radius: 10px;
  box-shadow: 0 3px 10px 1px rgba(0, 0, 0, 0.38),
              0 0 0 1px rgba(255, 255, 255, 0.14);
}
.macshot-card.dragging {
  opacity: 0.4;
}
.macshot-play {
  background-color: rgba(0, 0, 0, 0.55);
  color: white;
  border-radius: 9999px;
  min-width: 40px;
  min-height: 40px;
  box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.35);
}
.macshot-duration {
  background-color: rgba(0, 0, 0, 0.6);
  color: white;
  border-radius: 4px;
  padding: 1px 5px;
  font-size: 11px;
  font-weight: bold;
  font-feature-settings: "tnum";
}
"""


def install_css():
    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_string(CSS)
    Gtk.StyleContext.add_provider_for_display(
        display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def image_size(path):
    info = GdkPixbuf.Pixbuf.get_file_info(path)
    if info is None or info[0] is None:
        raise GLib.Error('Unrecognised image: %s' % path)
    return info[1], info[2]


def load_preview_texture(path, width, height):
    """Decode ``path`` scaled to fit ``width`` × ``height`` into a Gdk.MemoryTexture."""
    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, width, height, True)
    fmt = Gdk.MemoryFormat.R8G8B8A8 if pixbuf.get_has_alpha() else Gdk.MemoryFormat.R8G8B8
    return Gdk.MemoryTexture.new(pixbuf.get_width(), pixbuf.get_height(), fmt,
                                 pixbuf.read_pixel_bytes(), pixbuf.get_rowstride())


def user_dir(kind, fallback):
    path = GLib.get_user_special_dir(kind)
    return path or os.path.join(GLib.get_home_dir(), fallback)


class SlideBin(Gtk.Widget):
    """Draws its child shifted right by ``offset`` px and faded by ``fade``.

    Wayland clients can't move their own window, so the slide-in and the swipe animate the
    content inside the window; the window's surface clips whatever slides past its edge.
    """

    __gtype_name__ = 'MacshotSlideBin'

    def __init__(self, child):
        super().__init__()
        self._child = child
        self._offset = 0.0
        self._fade = 1.0
        child.set_parent(self)

    def do_dispose(self):
        if self._child is not None:
            self._child.unparent()
            self._child = None
        Gtk.Widget.do_dispose(self)

    def do_measure(self, orientation, for_size):
        if self._child is None:
            return (0, 0, -1, -1)
        return self._child.measure(orientation, for_size)

    def do_size_allocate(self, width, height, baseline):
        if self._child is not None:
            self._child.allocate(width, height, baseline, None)

    def do_snapshot(self, snapshot):
        if self._child is None:
            return
        snapshot.save()
        snapshot.translate(Graphene.Point().init(self._offset, 0))
        snapshot.push_opacity(self._fade)
        self.snapshot_child(self._child, snapshot)
        snapshot.pop()
        snapshot.restore()

    def set_state(self, offset, fade):
        self._offset = float(offset)
        self._fade = min(1.0, max(0.0, float(fade)))
        self.queue_draw()

    @property
    def offset(self):
        return self._offset


class ThumbnailController:
    """Owns one thumbnail window and runs the effects of its ``PendingCapture``."""

    def __init__(self, app, manager, number, temp_path, final_path, monitor, stack_index,
                 timeout_seconds):
        self.app = app
        self.manager = manager
        self.number = number
        self.title = 'macshot-thumbnail-%d' % number
        self.monitor = monitor
        self.stack_index = stack_index
        self.is_video = media.is_video(temp_path)
        self.model = state.PendingCapture(temp_path, final_path, timeout_seconds,
                                          video=self.is_video)
        self.saved_path = None

        self._timer_id = 0
        self._slide_in_id = 0
        self._animation = None
        self._mode = None          # None | 'swipe' | 'dnd' for the current press
        self._moved = False
        self._drag_cancelled = False
        self._ready_emitted = False
        self._popover = None
        self._markup_done_called = False

        self.duration_text = ''
        if self.is_video:
            from . import video  # GStreamer is only loaded once a recording shows up
            poster = video.load_poster(temp_path, geometry.MAX_PREVIEW_W * PREVIEW_OVERSAMPLE,
                                       geometry.MAX_PREVIEW_H * PREVIEW_OVERSAMPLE)
            img_w, img_h = poster.width, poster.height
            texture = poster.texture
            self.duration_text = media.format_duration(poster.duration)
            self.card_w, self.card_h = geometry.preview_size(img_w, img_h)
        else:
            img_w, img_h = image_size(temp_path)
            self.card_w, self.card_h = geometry.preview_size(img_w, img_h)
            texture = load_preview_texture(temp_path, self.card_w * PREVIEW_OVERSAMPLE,
                                           self.card_h * PREVIEW_OVERSAMPLE)
        self.win_w, self.win_h = geometry.window_size(self.card_w, self.card_h)
        self._build(texture)

    # -- construction ----------------------------------------------------------------------------
    def _build(self, texture):
        win = Gtk.Window(application=self.app)
        win.set_title(self.title)
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_default_size(self.win_w, self.win_h)
        win.add_css_class('macshot-thumbnail')
        win.connect('close-request', self._on_close_request)
        win.connect('map', self._on_map)
        self.window = win

        picture = Gtk.Picture.new_for_paintable(texture)
        picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        picture.set_can_shrink(True)
        picture.set_size_request(self.card_w, self.card_h)
        self.picture = picture

        card = Gtk.Box()
        card.add_css_class('macshot-card')
        card.set_overflow(Gtk.Overflow.HIDDEN)
        card.set_size_request(self.card_w, self.card_h)
        card.set_halign(Gtk.Align.CENTER)
        card.set_valign(Gtk.Align.CENTER)
        m = geometry.SHADOW_MARGIN
        card.set_margin_top(m)
        card.set_margin_bottom(m)
        card.set_margin_start(m)
        card.set_margin_end(m)
        card.append(self._video_overlay(picture) if self.is_video else picture)
        card.set_tooltip_text(None)
        self.card = card

        self.slide = SlideBin(card)
        self.slide.set_state(self.win_w, 0.0)  # off to the right until the slide-in starts
        win.set_child(self.slide)

        self._install_actions()
        self._install_controllers()

    def _video_overlay(self, picture):
        """The poster with a play badge in the middle and the duration at the bottom right."""
        overlay = Gtk.Overlay()
        overlay.set_child(picture)
        play = Gtk.Image.new_from_icon_name('media-playback-start-symbolic')
        play.set_pixel_size(18)
        play.add_css_class('macshot-play')
        play.set_halign(Gtk.Align.CENTER)
        play.set_valign(Gtk.Align.CENTER)
        play.set_can_target(False)
        overlay.add_overlay(play)
        if self.duration_text:
            label = Gtk.Label(label=self.duration_text)
            label.add_css_class('macshot-duration')
            label.set_halign(Gtk.Align.END)
            label.set_valign(Gtk.Align.END)
            label.set_margin_end(6)
            label.set_margin_bottom(6)
            label.set_can_target(False)
            overlay.add_overlay(label)
            self.duration_label = label
        self.play_badge = play
        return overlay

    def _install_actions(self):
        group = Gio.SimpleActionGroup()
        entries = {
            'save-desktop': lambda: self._save_to(user_dir(
                GLib.UserDirectory.DIRECTORY_DESKTOP, 'Desktop')),
            'save-documents': lambda: self._save_to(user_dir(
                GLib.UserDirectory.DIRECTORY_DOCUMENTS, 'Documents')),
            'save-clipboard': lambda: self.dispatch(self.model.copy_to_clipboard()),
            'open-markup': self.open_markup,
            'show-in-files': lambda: self.dispatch(self.model.show_in_files()),
            'delete': lambda: self.dispatch(self.model.delete()),
            'close': self.close,
        }
        for name, fn in entries.items():
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', lambda _a, _p, fn=fn: fn())
            group.add_action(action)
        self.window.insert_action_group('thumb', group)

        menu = Gio.Menu()
        save = Gio.Menu()
        save.append('Save to Desktop', 'thumb.save-desktop')
        save.append('Save to Documents', 'thumb.save-documents')
        # A recording goes on the clipboard as a file (saved first), hence plain "Copy".
        save.append('Copy' if self.is_video else 'Save to Clipboard', 'thumb.save-clipboard')
        menu.append_section(None, save)
        open_ = Gio.Menu()
        if not self.is_video:  # Markup edits images only; a click plays a recording
            open_.append('Open in Markup', 'thumb.open-markup')
        open_.append('Show in Files', 'thumb.show-in-files')
        menu.append_section(None, open_)
        end = Gio.Menu()
        end.append('Delete', 'thumb.delete')
        end.append('Close', 'thumb.close')
        menu.append_section(None, end)
        self._menu_model = menu

    def _install_controllers(self):
        motion = Gtk.EventControllerMotion()
        motion.connect('enter', lambda *_: self.dispatch(self.model.hold(state.HOVER)))
        motion.connect('leave', lambda *_: self.dispatch(self.model.release(state.HOVER)))
        self.window.add_controller(motion)
        self._motion = motion

        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self._on_key)
        self.window.add_controller(keys)

        click = Gtk.GestureClick()
        click.set_button(0)
        click.connect('pressed', self._on_pressed)
        click.connect('released', self._on_released)
        self.card.add_controller(click)

        drag = Gtk.GestureDrag()
        drag.set_button(Gdk.BUTTON_PRIMARY)
        drag.connect('drag-begin', self._on_drag_begin)
        drag.connect('drag-update', self._on_drag_update)
        drag.connect('drag-end', self._on_drag_end)
        drag.connect('cancel', self._on_drag_gesture_cancel)
        self.card.add_controller(drag)
        self._drag_gesture = drag

        source = Gtk.DragSource()
        source.set_actions(Gdk.DragAction.COPY)
        source.connect('prepare', self._on_dnd_prepare)
        source.connect('drag-begin', self._on_dnd_begin)
        source.connect('drag-cancel', self._on_dnd_cancel)
        source.connect('drag-end', self._on_dnd_end)
        self.card.add_controller(source)

    # -- lifecycle -------------------------------------------------------------------------------
    def present(self):
        self.window.present()

    def _on_map(self, _win):
        if not self._ready_emitted:
            self._ready_emitted = True
            self.app.emit_thumbnail_ready(self.title, self.monitor, self.stack_index)
            self.dispatch(self.model.shown())
            # Give the extension a moment to place the window before sliding in.
            self._slide_in_id = GLib.timeout_add(60, self._start_slide_in)

    def _start_slide_in(self):
        self._slide_in_id = 0
        if not self.model.finished:
            self._animate(self.slide.offset, 0.0, 0.0, 1.0, 280, Adw.Easing.EASE_OUT_CUBIC)
        return GLib.SOURCE_REMOVE

    def restack(self, stack_index):
        """Another thumbnail on this monitor went away: tell the extension the new slot."""
        if stack_index == self.stack_index:
            return
        self.stack_index = stack_index
        if self._ready_emitted and not self.model.finished:
            self.app.emit_thumbnail_ready(self.title, self.monitor, self.stack_index)

    def commit_pending(self):
        self.dispatch(self.model.commit_pending())

    def close(self):
        self.dispatch(self.model.close())

    def open_markup(self):
        self.dispatch(self.model.open_markup())

    def _save_to(self, directory):
        self.dispatch(self.model.save_to(directory))

    def _on_close_request(self, _win):
        if not self.model.finished:
            self.close()  # commits, then _teardown destroys the window
        return True  # destruction is ours; GTK must not close it a second time

    def _on_key(self, _ctrl, keyval, _code, _mods):
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        # Mutter may hand the new thumbnail keyboard focus while the user is still typing in
        # another window; only act on opening/destructive keys when the pointer is on it.
        if not self._motion.contains_pointer():
            return False
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self.open_markup()
            return True
        if keyval in (Gdk.KEY_Delete, Gdk.KEY_BackSpace):
            self.dispatch(self.model.delete())
            return True
        return False

    # -- effects ---------------------------------------------------------------------------------
    def dispatch(self, effects):
        effects = list(effects)
        copy = next((i for i, e in enumerate(effects) if isinstance(e, state.CopyToClipboard)),
                    None)
        if copy is not None:
            self._dispatch_focused(effects, copy)
            return
        for effect in effects:
            try:
                self._run(effect)
            except Exception as e:  # keep the remaining effects (e.g. Finish) running
                print('macshot-app: %s failed: %s' % (type(effect).__name__, e), flush=True)

    def _dispatch_focused(self, effects, copy_index):
        """Run ``effects`` with the window focused when the clipboard is set.

        On Wayland only the client with keyboard focus may set the clipboard. Hiding the window
        first (the usual effect order) drops that focus, so the window stays mapped but
        invisible until the copy is done. If it isn't focused (it never takes focus by itself),
        it asks for focus (the menu click is the user interaction that allows it) and the copy
        and the rest run once it is active, or after a short wait.
        """
        before, after = effects[:copy_index], effects[copy_index:]
        hide_later = False
        for effect in before:
            if isinstance(effect, state.Hide):
                hide_later = True
                self._stop_animation()
                self._close_popover()
                self.slide.set_state(0.0, 0.0)
            else:
                self.dispatch([effect])
        if hide_later:
            after.insert(1, state.Hide())  # right after the copy
        pending = {'handler': 0, 'timeout': 0}

        def proceed(*_args):
            if pending['handler']:
                self.window.disconnect(pending['handler'])
                pending['handler'] = 0
            if pending['timeout']:
                GLib.source_remove(pending['timeout'])
                pending['timeout'] = 0
            for effect in after:
                try:
                    self._run(effect)
                except Exception as e:
                    print('macshot-app: %s failed: %s' % (type(effect).__name__, e), flush=True)
            return GLib.SOURCE_REMOVE

        def on_active(win, _pspec):
            if win.is_active():
                # Let GTK finish handling the focus change before the selection request.
                GLib.idle_add(proceed)
                win.disconnect(pending['handler'])
                pending['handler'] = 0
                GLib.source_remove(pending['timeout'])
                pending['timeout'] = 0

        if self.window.is_active():
            GLib.idle_add(proceed)
            return
        pending['handler'] = self.window.connect('notify::is-active', on_active)
        pending['timeout'] = GLib.timeout_add(1000, proceed)
        self.window.present()

    def _run(self, effect):
        if isinstance(effect, state.StartTimer):
            self._stop_timer()
            self._timer_id = GLib.timeout_add(effect.seconds * 1000, self._on_timeout)
        elif isinstance(effect, state.StopTimer):
            self._stop_timer()
        elif isinstance(effect, state.Hide):
            self._stop_animation()
            self._close_popover()
            self.window.set_visible(False)
        elif isinstance(effect, state.Show):
            self.slide.set_state(0.0, 1.0)
            self.window.present()
        elif isinstance(effect, state.Save):
            self.saved_path = files.commit_file(self.model.temp_path, effect.dest)
        elif isinstance(effect, state.CopyToClipboard):
            if self.is_video:
                self.app.copy_file_to_clipboard(self.saved_path or self.model.temp_path)
            else:
                self.app.copy_image_to_clipboard(self.model.temp_path)
        elif isinstance(effect, state.Discard):
            files.discard_file(self.model.temp_path)
        elif isinstance(effect, state.OpenMarkup):
            self._markup_done_called = False
            if not self.app.open_markup(self.model.temp_path, self._on_markup_done,
                                        title=self._drag_name()):
                self.dispatch(self.model.markup_failed())
        elif isinstance(effect, state.OpenFile):
            if self.saved_path:
                self.app.open_file(self.saved_path)
        elif isinstance(effect, state.Reveal):
            if self.saved_path:
                self.app.show_in_files(self.saved_path)
        elif isinstance(effect, state.Finish):
            self._teardown()

    def _on_timeout(self):
        self._timer_id = 0
        self.dispatch(self.model.timeout())
        return GLib.SOURCE_REMOVE

    def _stop_timer(self):
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _on_markup_done(self, saved=True):
        if self._markup_done_called:
            return
        self._markup_done_called = True
        exists = os.path.exists(self.model.temp_path)
        # Markup may call back from inside its own close handler; commit from the main loop.
        GLib.idle_add(lambda: (self.dispatch(self.model.markup_done(bool(saved), exists)),
                               GLib.SOURCE_REMOVE)[1])

    def _teardown(self):
        self._stop_timer()
        self._stop_animation()
        if self._slide_in_id:
            GLib.source_remove(self._slide_in_id)
            self._slide_in_id = 0
        self._close_popover()
        self.window.set_visible(False)
        # Finish often runs inside a handler of this window (a popover menu action, a key, a
        # gesture); destroying the window or unparenting the popover there would free widgets
        # GTK is still using. Destroy from the main loop instead.
        popover, self._popover = self._popover, None
        window = self.window

        def destroy():
            if popover is not None:
                popover.unparent()
            window.destroy()
            return GLib.SOURCE_REMOVE

        GLib.idle_add(destroy)
        self.manager.finished(self)

    def _release_stale_hover(self):
        """Drop the hover hold if the pointer is no longer over the window.

        Crossing events are unreliable while a drag-and-drop or a popover has the pointer, so a
        missed ``leave`` would otherwise keep the thumbnail up forever.
        """
        if not self._motion.contains_pointer():
            self.dispatch(self.model.release(state.HOVER))

    # -- animation -------------------------------------------------------------------------------
    def _animate(self, off_from, off_to, fade_from, fade_to, duration, easing, done=None):
        self._stop_animation()

        def step(value):
            # value runs 0 → 1; interpolate offset and fade together
            self.slide.set_state(off_from + (off_to - off_from) * value,
                                 fade_from + (fade_to - fade_from) * value)

        target = Adw.CallbackAnimationTarget.new(step)
        anim = Adw.TimedAnimation.new(self.slide, 0.0, 1.0, duration, target)
        anim.set_easing(easing)
        if done is not None:
            anim.connect('done', lambda *_: done())
        self._animation = anim
        anim.play()

    def _stop_animation(self):
        # pause() keeps the current frame; reset() would jump the card back to the start value.
        anim, self._animation = self._animation, None
        if anim is not None and anim.get_state() == Adw.AnimationState.PLAYING:
            anim.pause()

    # -- right-click menu, click -----------------------------------------------------------------
    def _on_pressed(self, gesture, n_press, x, y):
        self._moved = False
        if gesture.get_current_button() == Gdk.BUTTON_SECONDARY:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self._show_menu(x, y)

    def _on_released(self, gesture, n_press, x, y):
        if gesture.get_current_button() != Gdk.BUTTON_PRIMARY:
            return
        if self._moved or self._mode is not None or n_press != 1:
            return
        self.open_markup()

    def _show_menu(self, x, y):
        if self.model.phase != state.SHOWN:
            return
        if self._popover is None:
            self._popover = Gtk.PopoverMenu.new_from_model(self._menu_model)
            self._popover.set_parent(self.card)
            self._popover.set_has_arrow(False)
            self._popover.connect('closed', self._on_popover_closed)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        self._popover.set_pointing_to(rect)
        self.dispatch(self.model.hold(state.MENU))
        self._popover.popup()

    def _on_popover_closed(self, _popover):
        if self.model.finished:
            return
        self._release_stale_hover()
        self.dispatch(self.model.release(state.MENU))

    def _close_popover(self):
        if self._popover is not None and self._popover.get_visible():
            self._popover.popdown()

    # -- swipe right -----------------------------------------------------------------------------
    def _on_drag_begin(self, _gesture, _x, _y):
        self._mode = None
        self._moved = False

    def _on_drag_update(self, _gesture, dx, dy):
        if self.model.phase != state.SHOWN:
            return
        if self._mode is None:
            self._mode = geometry.classify_drag(dx, dy)
            if self._mode is not None:
                self._moved = True
            if self._mode == 'swipe':
                self._stop_animation()
                self.dispatch(self.model.hold(state.SWIPE))
        if self._mode == 'swipe':
            off = geometry.swipe_offset(dx)
            self.slide.set_state(off, geometry.swipe_opacity(off, self.card_w))

    def _on_drag_end(self, _gesture, dx, _dy):
        mode, self._mode = self._mode, None
        if mode != 'swipe':
            return
        self._finish_swipe(dx)

    def _on_drag_gesture_cancel(self, _gesture, _sequence):
        # Claimed by the DragSource (drag-and-drop started) or cancelled by the compositor.
        if self._mode == 'swipe':
            self._mode = None
            self._finish_swipe(0)

    def _finish_swipe(self, dx):
        off = self.slide.offset
        if self.model.phase == state.SHOWN and geometry.swipe_dismisses(dx, self.card_w):
            fade = geometry.swipe_opacity(off, self.card_w)
            self._animate(off, float(self.win_w), fade, 0.0, 180, Adw.Easing.EASE_OUT_CUBIC,
                          done=lambda: self.dispatch(self.model.swipe()))
        else:
            fade = geometry.swipe_opacity(off, self.card_w)
            self._animate(off, 0.0, fade, 1.0, 200, Adw.Easing.EASE_OUT_CUBIC)
            self.dispatch(self.model.release(state.SWIPE))

    # -- drag and drop out -----------------------------------------------------------------------
    def _on_dnd_prepare(self, source, x, y):
        if self.model.phase != state.SHOWN or self._mode == 'swipe':
            return None
        if self._mode is None:
            # The DragSource can handle the motion that crosses its threshold before the
            # GestureDrag has seen it (its offset is still 0, 0 then), so measure the travel
            # from the source's own start (x, y) and current point.
            ok, cx, cy = source.get_point(source.get_current_sequence())
            mode = geometry.classify_drag(cx - x, cy - y, decide_distance=0) if ok else 'dnd'
            if mode == 'swipe':
                self._mode = 'swipe'
                self._moved = True
                self._stop_animation()
                self.dispatch(self.model.hold(state.SWIPE))
                return None
        self._mode = 'dnd'
        self._moved = True
        try:
            return self._content_provider()
        except Exception as e:
            print('macshot-app: cannot prepare drag: %s' % e, flush=True)
            return None

    def _drag_name(self):
        return (os.path.basename(self.model.final_path)
                or os.path.basename(self.model.temp_path))

    def _content_provider(self):
        from .. import runtime_dir
        copy = files.make_drag_copy(self.model.temp_path, self._drag_name(),
                                    os.path.join(runtime_dir(), 'drag'),
                                    '%d-%d' % (os.getpid(), self.number))
        gfile = Gio.File.new_for_path(copy)
        file_list = Gdk.FileList.new_from_list([gfile])
        value = GObject.Value(Gdk.FileList, file_list)
        uris = GLib.Bytes.new((gfile.get_uri() + '\r\n').encode())
        return Gdk.ContentProvider.new_union([
            Gdk.ContentProvider.new_for_value(value),
            Gdk.ContentProvider.new_for_bytes('text/uri-list', uris),
        ])

    def _on_dnd_begin(self, source, _drag):
        self._drag_cancelled = False
        self.dispatch(self.model.drag_begin())
        paintable = Gtk.WidgetPaintable.new(self.picture)
        source.set_icon(paintable, self.card_w // 2, self.card_h // 2)
        self.card.add_css_class('dragging')

    def _on_dnd_cancel(self, _source, _drag, _reason):
        self._drag_cancelled = True
        return False  # let GTK animate the icon back

    def _on_dnd_end(self, _source, _drag, _delete_data):
        self.card.remove_css_class('dragging')
        self._mode = None
        self.dispatch(self.model.drag_end(not self._drag_cancelled))
        if not self.model.finished:
            self._release_stale_hover()
