"""Pure helpers for telling captures and recordings apart. No gi imports."""

import os

# What GNOME's screencast service writes (PLAN §1.4: .webm, or .mp4 when available), plus the
# usual containers in case a recording is renamed.
VIDEO_EXTENSIONS = ('.webm', '.mp4', '.mkv', '.mov', '.m4v', '.ogv')


def is_video(path):
    """True when ``path`` names a screen recording rather than an image."""
    return os.path.splitext(path or '')[1].lower() in VIDEO_EXTENSIONS


def format_duration(nanoseconds):
    """Duration label for the video thumbnail: ``0:05``, ``12:34``, ``1:02:03``.

    Returns '' for an unknown (None or negative) duration. Rounds to the nearest second, but a
    clip shorter than half a second still reads ``0:01`` rather than ``0:00``.
    """
    if nanoseconds is None or nanoseconds < 0:
        return ''
    seconds = int(round(nanoseconds / 1e9))
    if seconds == 0 and nanoseconds > 0:
        seconds = 1
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return '%d:%02d:%02d' % (hours, minutes, secs)
    return '%d:%02d' % (minutes, secs)
