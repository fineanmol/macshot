import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', '..', 'app'))

from macshot.thumbnail import geometry  # noqa: E402
from macshot.thumbnail.geometry import StackAllocator  # noqa: E402


class PreviewSize(unittest.TestCase):
    def test_landscape_fits_width(self):
        self.assertEqual(geometry.preview_size(3440, 1440, 240, 160), (240, 100))

    def test_portrait_fits_height(self):
        self.assertEqual(geometry.preview_size(1000, 2000, 240, 160), (80, 160))

    def test_never_upscaled(self):
        self.assertEqual(geometry.preview_size(100, 60, 240, 160), (100, 60))

    def test_thin_capture_keeps_min_side(self):
        self.assertEqual(geometry.preview_size(2000, 4, 240, 160, 48), (240, 48))

    def test_degenerate(self):
        self.assertEqual(geometry.preview_size(0, 10, 240, 160), (240, 160))

    def test_window_size_adds_margin(self):
        self.assertEqual(geometry.window_size(240, 100, 14), (268, 128))


class ClassifyDrag(unittest.TestCase):
    def test_undecided_below_distance(self):
        self.assertIsNone(geometry.classify_drag(3, 2, decide_distance=6))

    def test_right_is_swipe(self):
        self.assertEqual(geometry.classify_drag(20, 4), 'swipe')

    def test_left_is_dnd(self):
        self.assertEqual(geometry.classify_drag(-20, 0), 'dnd')

    def test_up_is_dnd(self):
        self.assertEqual(geometry.classify_drag(5, -30), 'dnd')

    def test_diagonal_right_up_is_dnd(self):
        self.assertEqual(geometry.classify_drag(20, -20), 'dnd')

    def test_zero_distance_forced_decision(self):
        self.assertEqual(geometry.classify_drag(0, 0, decide_distance=0), 'dnd')
        self.assertEqual(geometry.classify_drag(1, 0, decide_distance=0), 'swipe')


class Swipe(unittest.TestCase):
    def test_offset_never_negative(self):
        self.assertEqual(geometry.swipe_offset(-10), 0.0)
        self.assertEqual(geometry.swipe_offset(12.5), 12.5)

    def test_dismiss_threshold(self):
        self.assertFalse(geometry.swipe_dismisses(47, 100))   # min 48
        self.assertTrue(geometry.swipe_dismisses(48, 100))
        self.assertFalse(geometry.swipe_dismisses(71, 240))   # 30 % of 240 = 72
        self.assertTrue(geometry.swipe_dismisses(72, 240))

    def test_opacity(self):
        self.assertEqual(geometry.swipe_opacity(0, 200), 1.0)
        self.assertAlmostEqual(geometry.swipe_opacity(100, 200), 0.65)
        self.assertAlmostEqual(geometry.swipe_opacity(1000, 200), 0.3)
        self.assertEqual(geometry.swipe_opacity(10, 0), 1.0)

    def test_ease(self):
        self.assertEqual(geometry.ease_out_cubic(0), 0)
        self.assertEqual(geometry.ease_out_cubic(1), 1)
        self.assertGreater(geometry.ease_out_cubic(0.5), 0.5)


class Stack(unittest.TestCase):
    def test_slots_per_monitor(self):
        s = StackAllocator()
        self.assertEqual(s.allocate(0, 'a'), 0)
        self.assertEqual(s.allocate(0, 'b'), 1)
        self.assertEqual(s.allocate(1, 'c'), 0)
        self.assertEqual(s.count(0), 2)
        self.assertEqual(s.slot_of('b'), (0, 1))

    def test_gap_reused(self):
        s = StackAllocator()
        for k in 'abc':
            s.allocate(0, k)
        self.assertEqual(s.release('b'), (0, 1))
        self.assertEqual(s.allocate(0, 'd'), 1)

    def test_compact_moves_upper_down(self):
        s = StackAllocator()
        for k in 'abc':
            s.allocate(0, k)
        s.release('a')
        self.assertEqual(s.compact(0), [('b', 0), ('c', 1)])
        self.assertEqual(s.slot_of('c'), (0, 1))
        self.assertEqual(s.allocate(0, 'd'), 2)

    def test_release_unknown(self):
        self.assertIsNone(StackAllocator().release('x'))
        self.assertEqual(StackAllocator().compact(3), [])


if __name__ == '__main__':
    unittest.main()
