"""macshot-app: Adw.Application serving io.github.fineanmol.Macshot on the session bus.

The bus name is owned through GApplication (application id == bus name) and the interface from
``app/data/io.github.fineanmol.Macshot.xml`` is exported on the application's own connection at
``/io/github/fineanmol/Macshot``. D-Bus activation runs ``macshot-app --gapplication-service``;
the process stays alive while thumbnails, Markup windows or clipboard content it owns exist, and
quits after ``INACTIVITY_MS`` of idleness.
"""

import inspect
import os
import sys

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gio, GLib, GObject

from . import APP_ID, DBUS_INTERFACE, DBUS_XML_PATH, OBJECT_PATH, runtime_dir
from .settings import Settings
from .thumbnail import files, media
from .thumbnail.manager import ThumbnailManager, is_inside

INACTIVITY_MS = 60_000
ERROR_PREFIX = DBUS_INTERFACE + '.Error.'


def log(msg):
    print('macshot-app: ' + msg, file=sys.stderr, flush=True)


def load_interface_info():
    with open(DBUS_XML_PATH, encoding='utf-8') as f:
        node = Gio.DBusNodeInfo.new_for_xml(f.read())
    return node.lookup_interface(DBUS_INTERFACE)


class MacshotApplication(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.set_inactivity_timeout(INACTIVITY_MS)
        self.settings = None
        self.thumbnails = None
        self._connection = None
        self._registration_id = 0
        self._clipboard_hold = None

    # -- GApplication ----------------------------------------------------------------------------
    def do_startup(self):
        Adw.Application.do_startup(self)
        self.settings = Settings()
        self.thumbnails = ThumbnailManager(self)
        from .thumbnail.window import install_css
        install_css()
        files.cleanup_stale(os.path.join(runtime_dir(), 'drag'))

    def do_activate(self):
        # Nothing to show on plain activation: the app is driven over D-Bus. Keep it around for
        # the inactivity timeout so a launch from a terminal can be poked with gdbus.
        self.hold()
        GLib.timeout_add(INACTIVITY_MS, lambda: (self.release(), GLib.SOURCE_REMOVE)[1])

    def do_open(self, gfiles, _n_files, _hint):
        for gfile in gfiles:
            path = gfile.get_path()
            if path:
                self.open_markup(path, None)

    def do_dbus_register(self, connection, object_path):
        if not Adw.Application.do_dbus_register(self, connection, object_path):
            return False
        try:
            info = load_interface_info()
            self._registration_id = connection.register_object(
                OBJECT_PATH, info, self._on_method_call, None, None)
        except (GLib.Error, OSError) as e:
            log('cannot export %s: %s' % (DBUS_INTERFACE, e))
            return False
        self._connection = connection
        return True

    def do_dbus_unregister(self, connection, object_path):
        if self._registration_id:
            connection.unregister_object(self._registration_id)
            self._registration_id = 0
        self._connection = None
        Adw.Application.do_dbus_unregister(self, connection, object_path)

    # -- D-Bus methods ---------------------------------------------------------------------------
    def _on_method_call(self, _conn, _sender, _path, _iface, method, params, invocation):
        try:
            if method == 'ShowThumbnail':
                path, final_path, monitor = params.unpack()
                self._show_thumbnail(path, final_path, monitor)
            elif method == 'OpenMarkup':
                (path,) = params.unpack()
                if not os.path.isfile(path):
                    raise FileNotFoundError(path)
                if not self.open_markup(path, None, title=os.path.basename(path)):
                    invocation.return_dbus_error(ERROR_PREFIX + 'Unavailable',
                                                 'Markup is not available')
                    return
            elif method == 'CommitPending':
                # Windows are hidden synchronously before the reply goes out, so a caller that
                # waits for the reply knows no thumbnail is left to show up in its capture.
                self.thumbnails.commit_pending()
            else:
                invocation.return_dbus_error(ERROR_PREFIX + 'UnknownMethod', method)
                return
        except FileNotFoundError as e:
            invocation.return_dbus_error(ERROR_PREFIX + 'NotFound', 'No such file: %s' % e)
            return
        except PermissionError as e:
            invocation.return_dbus_error(ERROR_PREFIX + 'Denied', str(e))
            return
        except Exception as e:
            log('%s failed: %s' % (method, e))
            invocation.return_dbus_error(ERROR_PREFIX + 'Failed', str(e))
            return
        invocation.return_value(None)

    def _show_thumbnail(self, path, final_path, monitor):
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        # The thumbnail later moves `path` away; only accept files from our own temp folder.
        if not is_inside(path, runtime_dir()):
            raise PermissionError('%s is not inside %s' % (path, runtime_dir()))
        if final_path and not os.path.isabs(final_path):
            raise PermissionError('final_path must be absolute: %s' % final_path)
        if media.is_video(path) and not final_path:
            # A recording can't go "to the clipboard" without a file to point at.
            raise PermissionError('a recording needs a final_path')
        self.thumbnails.show(path, final_path, int(monitor))

    def emit_thumbnail_ready(self, title, monitor, stack_index):
        if self._connection is None:
            return
        try:
            self._connection.emit_signal(
                None, OBJECT_PATH, DBUS_INTERFACE, 'ThumbnailWindowReady',
                GLib.Variant('(sii)', (title, int(monitor), int(stack_index))))
        except GLib.Error as e:
            log('cannot emit ThumbnailWindowReady: %s' % e.message)

    # -- services used by thumbnails -------------------------------------------------------------
    def open_markup(self, path, on_done, title=None):
        """Open Markup (owner D's module) on ``path``. Returns False if it can't be opened.

        ``title`` is the file name shown in the window title ("Markup — <title>"): the capture's
        final name, since ``path`` is usually a temp file.
        """
        try:
            from .markup import open_markup
        except ImportError as e:
            log('Markup unavailable: %s' % e)
            return False
        callback = on_done if on_done is not None else (lambda saved: None)
        try:
            if title and _accepts_title(open_markup):
                try:
                    window = open_markup(self, path, callback, title=title)
                except TypeError as e:
                    if 'title' not in str(e):
                        raise
                    window = open_markup(self, path, callback)
            else:
                window = open_markup(self, path, callback)
        except Exception as e:
            log('cannot open Markup on %s: %s' % (path, e))
            return False
        # open_markup returns None when it cannot load the image (it then calls on_done(False)
        # from idle, which the caller ignores once it has handled the failure).
        return window is not None

    def copy_image_to_clipboard(self, path):
        """Put the image on the clipboard and stay alive while we own it.

        Wayland clipboards are served by the owning client, so the process must not quit while
        the image is still the current selection.
        """
        texture = Gdk.Texture.new_from_filename(path)
        self._set_clipboard(
            Gdk.ContentProvider.new_for_value(GObject.Value(Gdk.Texture, texture)))

    def copy_file_to_clipboard(self, path):
        """Put ``path`` on the clipboard as a file (a recording), like "Copy" in Files.

        Offers a Gdk.FileList (text/uri-list) plus GNOME's ``x-special/gnome-copied-files`` so
        pasting into Files copies the file and pasting into a chat or browser uploads it.
        """
        gfile = Gio.File.new_for_path(path)
        uri = gfile.get_uri()
        file_list = Gdk.FileList.new_from_list([gfile])
        self._set_clipboard(Gdk.ContentProvider.new_union([
            Gdk.ContentProvider.new_for_value(GObject.Value(Gdk.FileList, file_list)),
            Gdk.ContentProvider.new_for_bytes(
                'x-special/gnome-copied-files', GLib.Bytes.new(('copy\n' + uri).encode())),
            Gdk.ContentProvider.new_for_bytes(
                'text/uri-list', GLib.Bytes.new((uri + '\r\n').encode())),
        ]))

    def _set_clipboard(self, provider):
        display = Gdk.Display.get_default()
        if display is None:
            raise RuntimeError('no display')
        clipboard = display.get_clipboard()
        clipboard.set_content(provider)
        if self._clipboard_hold is None:
            self.hold()

            def on_changed(cb):
                if cb.is_local():
                    return
                cb.disconnect(self._clipboard_hold[1])
                self._clipboard_hold = None
                self.release()

            self._clipboard_hold = (clipboard, clipboard.connect('changed', on_changed))

    def open_file(self, path):
        """Open ``path`` in its default app (a recording in the video player)."""
        uri = Gio.File.new_for_path(path).get_uri()
        display = Gdk.Display.get_default()
        context = display.get_app_launch_context() if display is not None else None
        try:
            Gio.AppInfo.launch_default_for_uri(uri, context)
        except GLib.Error as e:
            log('cannot open %s: %s' % (path, e.message))

    def show_in_files(self, path):
        """Reveal ``path`` via org.freedesktop.FileManager1, else open its folder."""
        uri = Gio.File.new_for_path(path).get_uri()
        conn = self._connection or Gio.bus_get_sync(Gio.BusType.SESSION, None)

        def done(c, res):
            try:
                c.call_finish(res)
            except GLib.Error as e:
                log('FileManager1.ShowItems failed (%s); opening the folder' % e.message)
                folder = Gio.File.new_for_path(os.path.dirname(path)).get_uri()
                try:
                    Gio.AppInfo.launch_default_for_uri(folder, None)
                except GLib.Error as e2:
                    log('cannot open %s: %s' % (folder, e2.message))
            finally:
                self.release()

        self.hold()
        conn.call('org.freedesktop.FileManager1', '/org/freedesktop/FileManager1',
                  'org.freedesktop.FileManager1', 'ShowItems',
                  GLib.Variant('(ass)', ([uri], '')), None, Gio.DBusCallFlags.NONE, 5000,
                  None, done)


def _accepts_title(fn):
    """True when Markup's ``open_markup`` takes the optional ``title`` keyword."""
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return True  # can't tell; the TypeError fallback in open_markup handles it
    return 'title' in params or any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if len(argv) <= 1:
        # A bare launch behaves like D-Bus activation: run as a service.
        argv.append('--gapplication-service')
    app = MacshotApplication()
    return app.run(argv)
