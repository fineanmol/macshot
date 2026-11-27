import errno
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', '..', 'app'))

from macshot.thumbnail import files  # noqa: E402


def write(path, data=b'png'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def read(path):
    with open(path, 'rb') as f:
        return f.read()


class Names(unittest.TestCase):
    def test_candidate(self):
        self.assertEqual(files.candidate_path('/d/Shot a.png', 1), '/d/Shot a.png')
        self.assertEqual(files.candidate_path('/d/Shot a.png', 2), '/d/Shot a (2).png')
        self.assertEqual(files.candidate_path('/d/noext', 3), '/d/noext (3)')

    def test_unique_path(self):
        taken = {'/d/a.png', '/d/a (2).png'}
        self.assertEqual(files.unique_path('/d/a.png', taken.__contains__), '/d/a (3).png')
        self.assertEqual(files.unique_path('/d/b.png', taken.__contains__), '/d/b.png')

    def test_expand_location(self):
        self.assertEqual(files.expand_location('~/Desktop', '/home/u'), '/home/u/Desktop')
        self.assertEqual(files.expand_location('~', '/home/u'), '/home/u')
        self.assertEqual(files.expand_location('', '/home/u'), '/home/u/Desktop')
        self.assertEqual(files.expand_location('/srv/shots', '/home/u'), '/srv/shots')


class Commit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.src = os.path.join(self.root, 'run', 'cap.png')
        write(self.src, b'image-bytes')

    def tearDown(self):
        self.tmp.cleanup()

    def test_moves_and_creates_folders(self):
        dest = os.path.join(self.root, 'new', 'deep', 'Screenshot.png')
        got = files.commit_file(self.src, dest)
        self.assertEqual(got, dest)
        self.assertEqual(read(dest), b'image-bytes')
        self.assertFalse(os.path.exists(self.src))

    def test_collision_gets_suffix(self):
        dest = os.path.join(self.root, 'Desktop', 'Screenshot.png')
        write(dest, b'old')
        write(os.path.join(self.root, 'Desktop', 'Screenshot (2).png'), b'old2')
        got = files.commit_file(self.src, dest)
        self.assertEqual(got, os.path.join(self.root, 'Desktop', 'Screenshot (3).png'))
        self.assertEqual(read(dest), b'old')
        self.assertEqual(read(got), b'image-bytes')

    def test_dangling_symlink_counts_as_taken(self):
        dest = os.path.join(self.root, 'D', 'x.png')
        os.makedirs(os.path.dirname(dest))
        os.symlink('/nonexistent/target', dest)
        self.assertEqual(files.commit_file(self.src, dest),
                         os.path.join(self.root, 'D', 'x (2).png'))

    def test_cross_device_uses_partial_and_cleans_up(self):
        dest = os.path.join(self.root, 'Desktop', 'Screenshot.png')
        real_link = os.link
        calls = []

        def fake_link(a, b):
            calls.append((a, b))
            if a == self.src:
                raise OSError(errno.EXDEV, 'cross-device')
            return real_link(a, b)

        with mock.patch('os.link', fake_link):
            got = files.commit_file(self.src, dest)
        self.assertEqual(got, dest)
        self.assertEqual(read(dest), b'image-bytes')
        self.assertFalse(os.path.exists(self.src))
        self.assertEqual(sorted(os.listdir(os.path.dirname(dest))), ['Screenshot.png'])
        self.assertTrue(any('.macshot-partial' in a for a, _ in calls))

    def test_no_hardlinks_falls_back_to_exclusive_copy(self):
        dest = os.path.join(self.root, 'Desktop', 'Screenshot.png')
        write(dest, b'old')

        def no_link(a, b):
            raise OSError(errno.EPERM, 'no links')

        with mock.patch('os.link', no_link):
            got = files.commit_file(self.src, dest)
        self.assertEqual(got, os.path.join(self.root, 'Desktop', 'Screenshot (2).png'))
        self.assertEqual(read(got), b'image-bytes')
        self.assertEqual(read(dest), b'old')
        self.assertFalse(os.path.exists(self.src))

    def test_race_on_candidate_moves_to_next(self):
        dest = os.path.join(self.root, 'Desktop', 'Screenshot.png')
        os.makedirs(os.path.dirname(dest))
        real_link = os.link
        raced = []

        def racing_link(a, b):
            if not raced:
                raced.append(b)
                write(b, b'someone else')  # appears between the check and the link
            return real_link(a, b)

        with mock.patch('os.link', racing_link):
            got = files.commit_file(self.src, dest)
        self.assertEqual(got, os.path.join(self.root, 'Desktop', 'Screenshot (2).png'))
        self.assertEqual(read(dest), b'someone else')

    def test_missing_source_raises(self):
        with self.assertRaises(FileNotFoundError):
            files.commit_file(os.path.join(self.root, 'nope.png'),
                              os.path.join(self.root, 'D', 'x.png'))

    def test_discard(self):
        self.assertTrue(files.discard_file(self.src))
        self.assertFalse(files.discard_file(self.src))


class DragCopies(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.src = os.path.join(self.root, 'cap.png')
        write(self.src, b'abc')

    def tearDown(self):
        self.tmp.cleanup()

    def test_copy_has_nice_name_and_survives_source_removal(self):
        drag_root = os.path.join(self.root, 'drag')
        copy = files.make_drag_copy(self.src, 'Screenshot 1.png', drag_root, 7)
        self.assertEqual(copy, os.path.join(drag_root, '7', 'Screenshot 1.png'))
        os.unlink(self.src)
        self.assertEqual(read(copy), b'abc')

    def test_copy_replaces_previous(self):
        drag_root = os.path.join(self.root, 'drag')
        files.make_drag_copy(self.src, 'n.png', drag_root, 1)
        write(self.src, b'new')
        copy = files.make_drag_copy(self.src, 'n.png', drag_root, 1)
        self.assertEqual(read(copy), b'new')

    def test_cleanup_stale(self):
        drag_root = os.path.join(self.root, 'drag')
        old = files.make_drag_copy(self.src, 'a.png', drag_root, 'old')
        files.make_drag_copy(self.src, 'b.png', drag_root, 'new')
        past = time.time() - 2 * 86400
        os.utime(os.path.dirname(old), (past, past))
        self.assertEqual(files.cleanup_stale(drag_root), 1)
        self.assertEqual(os.listdir(drag_root), ['new'])
        self.assertEqual(files.cleanup_stale(os.path.join(self.root, 'absent')), 0)


if __name__ == '__main__':
    unittest.main()
