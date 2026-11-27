import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', '..', 'app'))

from macshot.thumbnail import media  # noqa: E402


class IsVideo(unittest.TestCase):
    def test_recordings(self):
        for name in ('Screen Recording 2026-11-25 at 10.15.30.webm', 'a.mp4', 'A.WEBM', 'x.mkv'):
            self.assertTrue(media.is_video('/run/user/1000/macshot/' + name), name)

    def test_images_and_odd_names(self):
        for name in ('Screenshot.png', 'webm', '.webm.png', '', None, 'x.webm.png'):
            self.assertFalse(media.is_video(name), name)


class FormatDuration(unittest.TestCase):
    def test_values(self):
        s = 1_000_000_000
        self.assertEqual(media.format_duration(5 * s), '0:05')
        self.assertEqual(media.format_duration(int(4.6 * s)), '0:05')
        self.assertEqual(media.format_duration(754 * s), '12:34')
        self.assertEqual(media.format_duration(3723 * s), '1:02:03')

    def test_short_clip_is_never_zero(self):
        self.assertEqual(media.format_duration(200_000_000), '0:01')
        self.assertEqual(media.format_duration(0), '0:00')

    def test_unknown(self):
        self.assertEqual(media.format_duration(None), '')
        self.assertEqual(media.format_duration(-1), '')


def _gst():
    try:
        import gi
        gi.require_version('Gst', '1.0')
        gi.require_version('Gdk', '4.0')
        from gi.repository import Gst
        Gst.init(None)
        for name in ('videotestsrc', 'vp8enc', 'webmmux', 'decodebin', 'appsink'):
            if Gst.ElementFactory.find(name) is None:
                return None
        return Gst
    except (ImportError, ValueError):
        return None


@unittest.skipIf(_gst() is None, 'GStreamer with VP8/WebM is not available')
class Poster(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='macshot-test-')
        self.path = os.path.join(self.dir, 'clip.webm')
        Gst = _gst()
        pipeline = Gst.parse_launch(
            'videotestsrc num-buffers=20 pattern=red ! video/x-raw,width=640,height=360,'
            'framerate=10/1 ! videoconvert ! vp8enc deadline=1 ! webmmux ! filesink name=out')
        pipeline.get_by_name('out').set_property('location', self.path)
        pipeline.set_state(Gst.State.PLAYING)
        msg = pipeline.get_bus().timed_pop_filtered(
            10 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
        pipeline.set_state(Gst.State.NULL)
        self.assertIsNotNone(msg)
        self.assertEqual(msg.type, Gst.MessageType.EOS)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_poster_is_scaled_first_frame_with_duration(self):
        from macshot.thumbnail import video
        poster = video.load_poster(self.path, 480, 320)
        self.assertEqual((poster.width, poster.height), (640, 360))
        self.assertEqual((poster.texture.get_width(), poster.texture.get_height()), (480, 270))
        self.assertEqual(media.format_duration(poster.duration), '0:02')
        # The test pattern is solid red: check the centre pixel of the decoded frame.
        from gi.repository import Gdk
        downloader = Gdk.TextureDownloader.new(poster.texture)
        downloader.set_format(Gdk.MemoryFormat.R8G8B8A8)
        data, stride = downloader.download_bytes()
        raw = data.get_data()
        off = 135 * stride + 240 * 4
        r, g, b = raw[off], raw[off + 1], raw[off + 2]
        self.assertGreater(r, 200)
        self.assertLess(g, 60)
        self.assertLess(b, 60)

    def test_small_video_is_not_upscaled(self):
        from macshot.thumbnail import video
        poster = video.load_poster(self.path, 1000, 1000)
        self.assertEqual((poster.texture.get_width(), poster.texture.get_height()), (640, 360))

    def test_not_a_video_raises(self):
        from macshot.thumbnail import video
        bad = os.path.join(self.dir, 'bad.webm')
        with open(bad, 'wb') as f:
            f.write(b'not a video at all' * 100)
        with self.assertRaises(Exception):
            video.load_poster(bad, 240, 160)


if __name__ == '__main__':
    unittest.main()
