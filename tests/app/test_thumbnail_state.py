import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', '..', 'app'))

from macshot.thumbnail import state  # noqa: E402
from macshot.thumbnail.state import (  # noqa: E402
    CopyToClipboard, Discard, Finish, Hide, OpenFile, OpenMarkup, PendingCapture, Reveal, Save,
    Show, StartTimer, StopTimer)

TEMP = '/run/user/1000/macshot/cap.png'
FINAL = '/home/u/Desktop/Screenshot 2026-11-25 at 10.15.30.png'


def make(final=FINAL, timeout=5):
    p = PendingCapture(TEMP, final, timeout)
    return p


class StartAndTimer(unittest.TestCase):
    def test_shown_starts_timer_once(self):
        p = make()
        self.assertEqual(p.shown(), [StartTimer(5)])
        self.assertEqual(p.shown(), [])

    def test_timeout_clamped_to_one_second(self):
        self.assertEqual(make(timeout=0).shown(), [StartTimer(1)])

    def test_timeout_commits_to_final(self):
        p = make()
        p.shown()
        self.assertEqual(p.timeout(), [StopTimer(), Hide(), Save(FINAL), Finish(state.SAVED)])
        self.assertTrue(p.finished)
        self.assertEqual(p.outcome, state.SAVED)

    def test_events_after_finish_are_ignored(self):
        p = make()
        p.shown()
        p.timeout()
        for ev in (p.timeout, p.swipe, p.close, p.commit_pending, p.delete, p.open_markup,
                   p.copy_to_clipboard, p.show_in_files, p.drag_begin):
            self.assertEqual(ev(), [])
        self.assertEqual(p.save_to('/x'), [])
        self.assertEqual(p.hold(state.HOVER), [])
        self.assertEqual(p.release(state.HOVER), [])


class Hover(unittest.TestCase):
    def test_hover_pauses_and_leave_restarts_full_timeout(self):
        p = make()
        p.shown()
        self.assertEqual(p.hold(state.HOVER), [StopTimer()])
        self.assertEqual(p.timeout(), [])  # a stale timer firing while hovered does nothing
        self.assertFalse(p.finished)
        self.assertEqual(p.release(state.HOVER), [StartTimer(5)])

    def test_hover_before_shown_does_not_start_timer_on_leave(self):
        p = make()
        p.hold(state.HOVER)
        self.assertEqual(p.release(state.HOVER), [])
        self.assertEqual(p.shown(), [StartTimer(5)])

    def test_hovered_when_shown_does_not_start(self):
        p = make()
        p.hold(state.HOVER)
        self.assertEqual(p.shown(), [])
        self.assertEqual(p.release(state.HOVER), [StartTimer(5)])

    def test_multiple_holds(self):
        p = make()
        p.shown()
        self.assertEqual(p.hold(state.HOVER), [StopTimer()])
        self.assertEqual(p.hold(state.MENU), [])
        self.assertEqual(p.release(state.HOVER), [])  # menu still open
        self.assertEqual(p.release(state.MENU), [StartTimer(5)])

    def test_release_unknown_hold_is_noop(self):
        p = make()
        p.shown()
        self.assertEqual(p.release(state.MENU), [])

    def test_close_and_commit_work_while_hovered(self):
        p = make()
        p.shown()
        p.hold(state.HOVER)
        self.assertEqual(p.commit_pending()[-1], Finish(state.SAVED))


class Commit(unittest.TestCase):
    def test_swipe_saves(self):
        p = make()
        p.shown()
        p.hold(state.SWIPE)
        self.assertEqual(p.swipe(), [StopTimer(), Hide(), Save(FINAL), Finish(state.SAVED)])

    def test_close_saves(self):
        p = make()
        p.shown()
        self.assertIn(Save(FINAL), p.close())

    def test_commit_pending_saves(self):
        p = make()
        p.shown()
        effects = p.commit_pending()
        self.assertLess(effects.index(Hide()), effects.index(Save(FINAL)))

    def test_save_to_other_folder_keeps_name(self):
        p = make()
        p.shown()
        self.assertEqual(
            p.save_to('/home/u/Documents'),
            [StopTimer(), Hide(),
             Save('/home/u/Documents/Screenshot 2026-11-25 at 10.15.30.png'),
             Finish(state.SAVED)])

    def test_copy_to_clipboard_writes_no_file(self):
        p = make()
        p.shown()
        effects = p.copy_to_clipboard()
        self.assertEqual(effects, [StopTimer(), Hide(), CopyToClipboard(), Discard(),
                                   Finish(state.CLIPBOARD)])
        self.assertFalse(any(isinstance(e, Save) for e in effects))

    def test_clipboard_destination_commit(self):
        p = make(final='')
        p.shown()
        self.assertTrue(p.to_clipboard)
        self.assertEqual(p.timeout(), [StopTimer(), Hide(), CopyToClipboard(), Discard(),
                                       Finish(state.CLIPBOARD)])

    def test_save_to_with_clipboard_destination_uses_temp_name(self):
        p = make(final='')
        self.assertIn(Save('/d/cap.png'), p.save_to('/d'))

    def test_show_in_files_saves_then_reveals(self):
        p = make()
        p.shown()
        self.assertEqual(p.show_in_files(), [StopTimer(), Hide(), Save(FINAL), Reveal(),
                                             Finish(state.SAVED)])

    def test_delete_discards(self):
        p = make()
        p.shown()
        self.assertEqual(p.delete(), [StopTimer(), Hide(), Discard(), Finish(state.DELETED)])


class Markup(unittest.TestCase):
    def test_open_markup_hides_and_blocks_commit(self):
        p = make()
        p.shown()
        self.assertEqual(p.open_markup(), [StopTimer(), Hide(), OpenMarkup()])
        self.assertEqual(p.phase, state.EDITING)
        self.assertEqual(p.commit_pending(), [])
        self.assertEqual(p.timeout(), [])
        self.assertEqual(p.swipe(), [])
        self.assertFalse(p.finished)

    def test_markup_done_commits_edited_temp(self):
        p = make()
        p.shown()
        p.open_markup()
        self.assertEqual(p.markup_done(True), [StopTimer(), Hide(), Save(FINAL),
                                               Finish(state.SAVED)])

    def test_markup_closed_without_saving_still_commits(self):
        p = make()
        p.shown()
        p.open_markup()
        self.assertIn(Save(FINAL), p.markup_done(False))

    def test_markup_deleted_file(self):
        p = make()
        p.shown()
        p.open_markup()
        self.assertEqual(p.markup_done(False, temp_exists=False),
                         [StopTimer(), Hide(), Finish(state.MISSING)])

    def test_markup_done_only_once(self):
        p = make()
        p.shown()
        p.open_markup()
        p.markup_done(True)
        self.assertEqual(p.markup_done(True), [])

    def test_markup_done_without_markup_is_ignored(self):
        p = make()
        p.shown()
        self.assertEqual(p.markup_done(True), [])

    def test_markup_failed_shows_again(self):
        p = make()
        p.shown()
        p.open_markup()
        self.assertEqual(p.markup_failed(), [Show(), StartTimer(5)])
        self.assertEqual(p.phase, state.SHOWN)

    def test_markup_to_clipboard_destination(self):
        p = make(final='')
        p.shown()
        p.open_markup()
        self.assertIn(CopyToClipboard(), p.markup_done(True))


class Dragging(unittest.TestCase):
    def test_successful_drop_is_handled_without_saving(self):
        p = make()
        p.shown()
        self.assertEqual(p.drag_begin(), [StopTimer()])
        self.assertEqual(p.commit_pending(), [])  # mid-drag: left alone
        effects = p.drag_end(True)
        self.assertEqual(effects, [StopTimer(), Hide(), Discard(), Finish(state.DROPPED)])
        self.assertFalse(any(isinstance(e, Save) for e in effects))

    def test_cancelled_drag_keeps_thumbnail(self):
        p = make()
        p.shown()
        p.drag_begin()
        self.assertEqual(p.drag_end(False), [StartTimer(5)])
        self.assertEqual(p.phase, state.SHOWN)
        self.assertFalse(p.finished)

    def test_cancelled_drag_while_hovered_keeps_paused(self):
        p = make()
        p.shown()
        p.hold(state.HOVER)
        self.assertEqual(p.drag_begin(), [])
        self.assertEqual(p.drag_end(False), [])
        self.assertEqual(p.release(state.HOVER), [StartTimer(5)])

    def test_hover_changes_during_drag_are_tracked(self):
        p = make()
        p.shown()
        p.drag_begin()
        self.assertEqual(p.hold(state.HOVER), [])
        self.assertEqual(p.release(state.HOVER), [])
        self.assertEqual(p.drag_end(False), [StartTimer(5)])

    def test_drag_end_without_begin(self):
        p = make()
        p.shown()
        self.assertEqual(p.drag_end(True), [])


if __name__ == '__main__':
    unittest.main()


VTEMP = '/run/user/1000/macshot/rec.webm'
VFINAL = '/home/u/Desktop/Screen Recording 2026-11-25 at 10.15.30.webm'


def make_video(timeout=5):
    p = PendingCapture(VTEMP, VFINAL, timeout, video=True)
    p.shown()
    return p


class Video(unittest.TestCase):
    def test_recording_needs_final_path(self):
        with self.assertRaises(ValueError):
            PendingCapture(VTEMP, '', 5, video=True)

    def test_click_saves_then_opens_in_player(self):
        p = make_video()
        self.assertEqual(p.open_markup(), [StopTimer(), Hide(), Save(VFINAL), OpenFile(),
                                           Finish(state.SAVED)])
        self.assertTrue(p.finished)

    def test_open_in_player_after_finish_is_ignored(self):
        p = make_video()
        p.timeout()
        self.assertEqual(p.open_in_player(), [])

    def test_copy_saves_and_copies_the_file(self):
        p = make_video()
        self.assertEqual(p.copy_to_clipboard(), [StopTimer(), Hide(), Save(VFINAL),
                                                 CopyToClipboard(), Finish(state.SAVED)])

    def test_deferred_save_is_unchanged(self):
        p = make_video()
        self.assertEqual(p.timeout(), [StopTimer(), Hide(), Save(VFINAL), Finish(state.SAVED)])
        p = make_video()
        self.assertEqual(p.swipe()[-2:], [Save(VFINAL), Finish(state.SAVED)])
        p = make_video()
        self.assertEqual(p.delete(), [StopTimer(), Hide(), Discard(), Finish(state.DELETED)])

    def test_save_to_other_folder_keeps_recording_name(self):
        p = make_video()
        self.assertIn(Save('/home/u/Documents/' + os.path.basename(VFINAL)),
                      p.save_to('/home/u/Documents'))

    def test_drop_is_handled(self):
        p = make_video()
        p.drag_begin()
        self.assertEqual(p.drag_end(True)[-1], Finish(state.DROPPED))
