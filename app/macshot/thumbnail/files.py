"""File operations for the deferred save. Standard library only (no gi), so it is unit-testable.

``commit_file`` moves the temp capture to its final place without ever overwriting an existing
file: it creates missing folders, adds `` (n)`` on collision (the same style as the extension's
naming.js), and works across filesystems ($XDG_RUNTIME_DIR is a tmpfs, the Desktop is not).
"""

import errno
import os
import shutil
import time


def split_name(path):
    """``/a/Screenshot x.png`` -> (``/a``, ``Screenshot x``, ``.png``)."""
    directory, name = os.path.split(path)
    stem, ext = os.path.splitext(name)
    if not stem:  # dotfile such as ".png": keep it as the stem
        stem, ext = name, ''
    return directory, stem, ext


def candidate_path(path, n):
    """The n-th candidate for ``path``: n == 1 is ``path`` itself, then `` (2)``, `` (3)``…"""
    if n <= 1:
        return path
    directory, stem, ext = split_name(path)
    return os.path.join(directory, f'{stem} ({n}){ext}')


def unique_path(path, exists=os.path.lexists, limit=10000):
    """First candidate of ``path`` for which ``exists`` is false."""
    for n in range(1, limit + 1):
        candidate = candidate_path(path, n)
        if not exists(candidate):
            return candidate
    raise FileExistsError(path)


_NO_LINK_ERRNOS = (errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EMLINK, errno.EACCES)


def _copy_exclusive(src, dest):
    """Create ``dest`` as a copy of ``src``; FileExistsError if ``dest`` is taken."""
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(fd, 'wb') as out, open(src, 'rb') as inp:
            shutil.copyfileobj(inp, out, 1 << 20)
    except BaseException:
        try:
            os.unlink(dest)
        except OSError:
            pass
        raise


def commit_file(src, dest, limit=10000):
    """Move ``src`` to ``dest`` or the first free `` (n)`` variant. Returns the path written.

    Placing the file is a hard link, which is atomic and never clobbers. When ``src`` is on
    another filesystem the data is first copied to a hidden partial file next to ``dest`` and
    that is linked into place, so the final name never shows a half-written file. Filesystems
    without hard links fall back to an exclusive create plus copy.
    """
    directory = os.path.dirname(dest) or '.'
    os.makedirs(directory, exist_ok=True)

    staged = src
    partial = None
    placed = None
    try:
        n = 1
        while n <= limit:
            candidate = candidate_path(dest, n)
            if os.path.lexists(candidate):
                n += 1
                continue
            try:
                os.link(staged, candidate)
                placed = candidate
                break
            except FileExistsError:
                n += 1
                continue
            except OSError as e:
                if e.errno == errno.EXDEV and partial is None:
                    partial = unique_path(os.path.join(
                        directory, '.%s.macshot-partial' % os.path.basename(dest)))
                    shutil.copyfile(src, partial)
                    staged = partial
                    continue  # retry the same candidate from the staged copy
                if e.errno in _NO_LINK_ERRNOS or e.errno == errno.EXDEV:
                    try:
                        _copy_exclusive(staged, candidate)
                    except FileExistsError:
                        n += 1
                        continue
                    placed = candidate
                    break
                raise
        if placed is None:
            raise FileExistsError(dest)
    finally:
        if partial is not None:
            try:
                os.unlink(partial)
            except OSError:
                pass

    try:
        os.unlink(src)
    except FileNotFoundError:
        pass
    return placed


def discard_file(path):
    try:
        os.unlink(path)
        return True
    except FileNotFoundError:
        return False


def make_drag_copy(src, nice_name, drag_root, key):
    """A copy of ``src`` named ``nice_name`` in ``drag_root/<key>/`` for drag-and-drop.

    Receivers (browsers, chat apps) may read a dropped file well after the drop, so the copy
    outlives the thumbnail; ``cleanup_stale`` removes old ones. A hard link is used when possible.
    """
    folder = os.path.join(drag_root, str(key))
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, nice_name)
    if os.path.lexists(dest):
        os.unlink(dest)
    try:
        os.link(src, dest)
    except OSError:
        shutil.copyfile(src, dest)
    return dest


def cleanup_stale(drag_root, max_age_seconds=24 * 3600, now=None):
    """Remove drag-copy folders older than ``max_age_seconds``. Returns how many were removed."""
    now = time.time() if now is None else now
    removed = 0
    try:
        entries = list(os.scandir(drag_root))
    except FileNotFoundError:
        return 0
    for entry in entries:
        try:
            if not entry.is_dir(follow_symlinks=False):
                continue
            if now - entry.stat(follow_symlinks=False).st_mtime < max_age_seconds:
                continue
            shutil.rmtree(entry.path, ignore_errors=True)
            removed += 1
        except OSError:
            continue
    return removed


def expand_location(location, home=None):
    """GSettings ``location`` (``~/Desktop`` style) to an absolute path."""
    home = home or os.path.expanduser('~')
    location = (location or '').strip() or '~/Desktop'
    if location == '~':
        return home
    if location.startswith('~/'):
        return os.path.join(home, location[2:])
    return os.path.abspath(location)
