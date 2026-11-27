"""Markup editor (PLAN §1.6 / §1.7).

Entry point: ``open_markup(app, path, on_done, title=None)``; ``on_done(saved:
bool)`` is called exactly once, when the window goes away (True after Done
wrote the image back to ``path``). ``title`` names the image in the window
title ("Markup — <title>"); the file's base name is used when it is None
(callers pass the final file name when ``path`` is a temp file).

Gtk is imported lazily so ``macshot.markup.model`` / ``editor`` stay usable
(and testable) without a display.
"""


def open_markup(app, path, on_done=None, title=None):
    """Open a Markup window on ``path``. Returns the window, or None if the
    image could not be loaded (``on_done(False)`` is then called from idle)."""
    from gi.repository import GLib

    from . import render
    from .window import MarkupWindow

    try:
        surface = render.load_surface(path)
    except Exception as e:  # noqa: BLE001
        print('macshot markup: cannot open %s: %s' % (path, e))
        if on_done is not None:
            GLib.idle_add(lambda: (on_done(False), False)[1])
        return None
    win = MarkupWindow(app, path, on_done, surface=surface, title=title)
    win.present()
    return win


__all__ = ['open_markup']
