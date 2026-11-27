"""Gio.Settings wrapper for the extension's schema (org.gnome.shell.extensions.macshot).

The schema ships with the extension, not in the system schema directory, so it is looked up in:
  1. ``$GSETTINGS_SCHEMA_DIR`` / the default source (if someone installed it system-wide),
  2. ``<repo>/extension/schemas`` next to this app (the app dir is resolved through symlinks),
  3. ``~/.local/share/gnome-shell/extensions/macshot@fineanmol/schemas``,
  4. ``/usr/share/gnome-shell/extensions/macshot@fineanmol/schemas``.
If none has a compiled schema the app still runs with the schema's defaults.
"""

import os

from gi.repository import Gio, GLib

from . import APP_DIR, EXTENSION_UUID, SCHEMA_ID
from .thumbnail.files import expand_location

DEFAULTS = {
    'location': '~/Desktop',
    'type': 'png',
    'name': 'Screenshot',
    'include-date': True,
    'disable-shadow': False,
    'show-thumbnail': True,
    'remember-selection': True,
    'show-cursor': False,
    'timer': 0,
    'sound': True,
    'thumbnail-timeout': 5,
}


def schema_dirs():
    return [
        os.path.join(os.path.dirname(APP_DIR), 'extension', 'schemas'),
        os.path.join(GLib.get_user_data_dir(), 'gnome-shell', 'extensions', EXTENSION_UUID,
                     'schemas'),
        os.path.join('/usr/share/gnome-shell/extensions', EXTENSION_UUID, 'schemas'),
    ]


def _lookup_schema():
    default = Gio.SettingsSchemaSource.get_default()
    if default is not None:
        schema = default.lookup(SCHEMA_ID, True)
        if schema is not None:
            return schema
    for directory in schema_dirs():
        if not os.path.isfile(os.path.join(directory, 'gschemas.compiled')):
            continue
        try:
            source = Gio.SettingsSchemaSource.new_from_directory(directory, default, False)
        except GLib.Error:
            continue
        schema = source.lookup(SCHEMA_ID, False)
        if schema is not None:
            return schema
    return None


class Settings:
    """Typed, read-mostly access to the macshot settings."""

    def __init__(self):
        schema = _lookup_schema()
        self._gsettings = Gio.Settings.new_full(schema, None, None) if schema else None
        if self._gsettings is None:
            print('macshot-app: schema %s not found, using defaults' % SCHEMA_ID, flush=True)

    @property
    def gsettings(self):
        return self._gsettings

    def _has(self, key):
        return (self._gsettings is not None
                and self._gsettings.props.settings_schema.has_key(key))

    def get(self, key):
        if self._has(key):
            return self._gsettings.get_value(key).unpack()
        return DEFAULTS[key]

    @property
    def thumbnail_timeout(self):
        try:
            return max(1, int(self.get('thumbnail-timeout')))
        except (TypeError, ValueError):
            return DEFAULTS['thumbnail-timeout']

    @property
    def location(self):
        return expand_location(self.get('location'))

    @property
    def show_thumbnail(self):
        return bool(self.get('show-thumbnail'))

    @property
    def image_type(self):
        return self.get('type')

    def connect_changed(self, key, callback):
        if self._has(key):
            return self._gsettings.connect('changed::' + key, lambda *_: callback())
        return 0
