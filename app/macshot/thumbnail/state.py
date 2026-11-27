"""Deferred-save state machine for one floating thumbnail (PLAN §1.5). No gi imports.

The capture sits in a temp file while the thumbnail is up. It is written to its final place only
when the thumbnail goes away: timeout, swipe right, the next capture (CommitPending), Close, or a
"Save to…" menu entry. Dropping it into another app counts as handled (nothing saved), Delete
discards it, and Markup edits the temp file in place before it is committed.

Every event returns a list of *effects* for the GTK layer to carry out, in order. The model does no
I/O itself, which keeps it unit-testable.
"""

import os
from dataclasses import dataclass

# --- phases -----------------------------------------------------------------------------------
SHOWN = 'shown'        # thumbnail visible, timer may be running
EDITING = 'editing'    # Markup is open on the temp file; thumbnail hidden, no commit possible
DRAGGING = 'dragging'  # a drag-and-drop is in progress
FINISHED = 'finished'  # terminal; every later event is ignored

# --- outcomes ---------------------------------------------------------------------------------
SAVED = 'saved'
CLIPBOARD = 'clipboard'
DROPPED = 'dropped'
DELETED = 'deleted'
MISSING = 'missing'    # the temp file vanished (e.g. Markup's Delete trashed it)

# --- hold reasons (each one pauses the timer while present) ----------------------------------
HOVER = 'hover'
MENU = 'menu'
SWIPE = 'swipe'


# --- effects ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class StartTimer:
    seconds: int


@dataclass(frozen=True)
class StopTimer:
    pass


@dataclass(frozen=True)
class Hide:
    pass


@dataclass(frozen=True)
class Show:
    """Show the thumbnail window again (Markup could not be opened)."""
    pass


@dataclass(frozen=True)
class Save:
    """Move the temp file to ``dest`` (collision-safe; parents created)."""
    dest: str


@dataclass(frozen=True)
class CopyToClipboard:
    pass


@dataclass(frozen=True)
class Discard:
    """Remove the temp file (if it still exists)."""
    pass


@dataclass(frozen=True)
class OpenMarkup:
    pass


@dataclass(frozen=True)
class Reveal:
    """Show the file just saved by the preceding Save effect in the file manager."""
    pass


@dataclass(frozen=True)
class OpenFile:
    """Open the file just saved by the preceding Save effect in its default app (a recording
    in the video player)."""
    pass


@dataclass(frozen=True)
class Finish:
    outcome: str


class PendingCapture:
    """State of one thumbnail's capture.

    ``final_path`` is where the file goes on a plain commit. An empty ``final_path`` means the
    capture's destination is the clipboard: committing copies it there and writes no file.

    ``video`` marks a screen recording: a click opens it in the default player (saved first, so
    the player gets the real file), there is no Markup, and Copy saves the file and puts it on
    the clipboard as a file. A recording always has a ``final_path``.
    """

    def __init__(self, temp_path, final_path, timeout_seconds, video=False):
        self.temp_path = temp_path
        self.final_path = final_path or ''
        self.video = bool(video)
        if self.video and not self.final_path:
            raise ValueError('a recording needs a final path')
        self.timeout_seconds = max(1, int(timeout_seconds))
        self.phase = SHOWN
        self.outcome = None
        self.holds = set()
        self._started = False

    # -- helpers -------------------------------------------------------------------------------
    @property
    def finished(self):
        return self.phase == FINISHED

    @property
    def to_clipboard(self):
        return not self.final_path

    def _timer_should_run(self):
        return self.phase == SHOWN and not self.holds

    def _finish(self, effects, outcome):
        self.phase = FINISHED
        self.outcome = outcome
        self.holds.clear()
        effects.append(Finish(outcome))
        return effects

    def _commit_default(self, reveal=False):
        effects = [StopTimer(), Hide()]
        if self.to_clipboard:
            effects += [CopyToClipboard(), Discard()]
            return self._finish(effects, CLIPBOARD)
        effects.append(Save(self.final_path))
        if reveal:
            effects.append(Reveal())
        return self._finish(effects, SAVED)

    # -- events --------------------------------------------------------------------------------
    def shown(self):
        """The window is on screen: start the countdown."""
        if self.phase != SHOWN or self._started:
            return []
        self._started = True
        return [StartTimer(self.timeout_seconds)] if self._timer_should_run() else []

    def hold(self, reason):
        """Pause the timer for ``reason`` (hover, open menu, swipe in progress)."""
        if self.phase != SHOWN:
            if self.phase != FINISHED:
                self.holds.add(reason)
            return []
        was_running = self._timer_should_run()
        self.holds.add(reason)
        return [StopTimer()] if was_running else []

    def release(self, reason):
        """Drop a hold. When the last hold goes, the full timeout starts again."""
        if reason not in self.holds:
            return []
        self.holds.discard(reason)
        if self._started and self._timer_should_run():
            return [StartTimer(self.timeout_seconds)]
        return []

    def timeout(self):
        if self.phase != SHOWN or self.holds:
            return []
        return self._commit_default()

    def swipe(self):
        """Swiped right (after the slide-out animation): save now."""
        if self.phase != SHOWN:
            return []
        return self._commit_default()

    def close(self):
        """Close from the menu: dismiss and save, as on macOS."""
        if self.phase != SHOWN:
            return []
        return self._commit_default()

    def commit_pending(self):
        """CommitPending from the extension (next capture). Editing and dragging are left alone."""
        if self.phase != SHOWN:
            return []
        return self._commit_default()

    def save_to(self, directory):
        """"Save to Desktop/Documents": the final file name in another folder."""
        if self.phase != SHOWN:
            return []
        name = os.path.basename(self.final_path) or os.path.basename(self.temp_path)
        effects = [StopTimer(), Hide(), Save(os.path.join(directory, name))]
        return self._finish(effects, SAVED)

    def copy_to_clipboard(self):
        """"Save to Clipboard": copy and write no file.

        A recording is copied as a file, which has to outlive the thumbnail: it is saved to its
        final place first and that file goes on the clipboard."""
        if self.phase != SHOWN:
            return []
        if self.video:
            effects = [StopTimer(), Hide(), Save(self.final_path), CopyToClipboard()]
            return self._finish(effects, SAVED)
        effects = [StopTimer(), Hide(), CopyToClipboard(), Discard()]
        return self._finish(effects, CLIPBOARD)

    def show_in_files(self):
        """"Show in Files": the file has to exist first, so commit, then reveal it."""
        if self.phase != SHOWN:
            return []
        if self.to_clipboard:
            return self._commit_default()
        return self._commit_default(reveal=True)

    def delete(self):
        if self.phase != SHOWN:
            return []
        return self._finish([StopTimer(), Hide(), Discard()], DELETED)

    def open_in_player(self):
        """Click on a recording: save it, then open the saved file in the default player."""
        if self.phase != SHOWN:
            return []
        effects = self._commit_default()
        effects.insert(len(effects) - 1, OpenFile())  # before Finish
        return effects

    def open_markup(self):
        if self.phase != SHOWN:
            return []
        if self.video:  # Markup edits images; a recording opens in the player instead
            return self.open_in_player()
        self.phase = EDITING
        return [StopTimer(), Hide(), OpenMarkup()]

    def markup_failed(self):
        """Markup could not be opened: bring the thumbnail back and restart the countdown."""
        if self.phase != EDITING:
            return []
        self.phase = SHOWN
        effects = [Show()]
        if self._timer_should_run():
            effects.append(StartTimer(self.timeout_seconds))
        return effects

    def markup_done(self, saved, temp_exists=True):
        """Markup closed. Done has written back to the temp file; commit whatever is there."""
        if self.phase != EDITING:
            return []
        self.phase = SHOWN  # so _commit_default runs from a regular state
        if not temp_exists:
            return self._finish([StopTimer(), Hide()], MISSING)
        return self._commit_default()

    def drag_begin(self):
        if self.phase != SHOWN:
            return []
        was_running = self._timer_should_run()
        self.phase = DRAGGING
        return [StopTimer()] if was_running else []

    def drag_end(self, success):
        """A completed drop counts as handled: nothing goes to final_path."""
        if self.phase != DRAGGING:
            return []
        if success:
            return self._finish([StopTimer(), Hide(), Discard()], DROPPED)
        self.phase = SHOWN
        return [StartTimer(self.timeout_seconds)] if self._timer_should_run() else []
