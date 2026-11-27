"""macshot-app: floating thumbnail and Markup editor for the macshot GNOME Shell extension.

This module is deliberately free of ``gi`` imports so pure submodules (and their unit tests) can
import the package without GTK being initialised.
"""

import os

APP_ID = 'io.github.fineanmol.Macshot'
DBUS_INTERFACE = 'io.github.fineanmol.Macshot'
OBJECT_PATH = '/io/github/fineanmol/Macshot'
SCHEMA_ID = 'org.gnome.shell.extensions.macshot'
EXTENSION_UUID = 'macshot@fineanmol'

# Real directory of the ``app/`` folder (the package's parent), symlinks resolved.
APP_DIR = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
DATA_DIR = os.path.join(APP_DIR, 'data')
DBUS_XML_PATH = os.path.join(DATA_DIR, APP_ID + '.xml')


def runtime_dir():
    """``$XDG_RUNTIME_DIR/macshot`` (falls back to /tmp when the variable is unset)."""
    base = os.environ.get('XDG_RUNTIME_DIR') or '/tmp'
    return os.path.join(base, 'macshot')
