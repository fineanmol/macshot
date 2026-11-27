"""application.open_markup passes the capture's final name as ``title`` when Markup takes it."""
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', '..', 'app'))

try:
    from macshot import application  # noqa: E402
except (ImportError, ValueError) as e:  # GTK/libadwaita missing
    application = None
    _why = str(e)


@unittest.skipIf(application is None, 'GTK not available')
class OpenMarkupTitle(unittest.TestCase):
    def _call(self, fn, title):
        fake = types.ModuleType('macshot.markup')
        fake.open_markup = fn
        app = types.SimpleNamespace()
        with mock.patch.dict(sys.modules, {'macshot.markup': fake}):
            return application.MacshotApplication.open_markup(app, '/tmp/x.png', None,
                                                               title=title)

    def test_title_passed_when_supported(self):
        seen = {}

        def open_markup(app, path, on_done, title=None):
            seen['title'] = title
            return object()
        self.assertTrue(self._call(open_markup, 'Screenshot 1.png'))
        self.assertEqual(seen['title'], 'Screenshot 1.png')

    def test_old_signature_still_works(self):
        seen = []

        def open_markup(app, path, on_done=None):
            seen.append(path)
            return object()
        self.assertTrue(self._call(open_markup, 'Screenshot 1.png'))
        self.assertEqual(seen, ['/tmp/x.png'])

    def test_kwargs_signature_gets_title(self):
        seen = {}

        def open_markup(app, path, on_done=None, **kw):
            seen.update(kw)
            return object()
        self._call(open_markup, 'n.png')
        self.assertEqual(seen, {'title': 'n.png'})

    def test_type_error_about_title_falls_back_once(self):
        calls = []

        def open_markup(app, path, on_done=None, **kw):
            calls.append(kw)
            if kw:
                raise TypeError("got an unexpected keyword argument 'title'")
            return object()
        self.assertTrue(self._call(open_markup, 'n.png'))
        self.assertEqual(calls, [{'title': 'n.png'}, {}])

    def test_other_errors_are_not_retried(self):
        calls = []

        def open_markup(app, path, on_done=None, title=None):
            calls.append(title)
            raise TypeError('broken inside')
        self.assertFalse(self._call(open_markup, 'n.png'))
        self.assertEqual(len(calls), 1)

    def test_none_window_is_failure(self):
        self.assertFalse(self._call(lambda app, path, on_done, title=None: None, 'n.png'))


if __name__ == '__main__':
    unittest.main()
