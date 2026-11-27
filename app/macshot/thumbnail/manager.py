"""Keeps track of the live thumbnails, their stack slots and the app's hold on them."""

import os

from . import files, geometry


class ThumbnailManager:
    def __init__(self, app):
        self.app = app
        self._counter = 0
        self._stack = geometry.StackAllocator()
        self._items = {}

    def show(self, temp_path, final_path, monitor):
        """Show a thumbnail for ``temp_path``. Falls back to saving at once if that fails."""
        from .window import ThumbnailController  # GTK import kept out of module import time

        self._counter += 1
        number = self._counter
        slot = self._stack.allocate(monitor, number)
        try:
            ctrl = ThumbnailController(self.app, self, number, temp_path, final_path, monitor,
                                       slot, self.app.settings.thumbnail_timeout)
        except Exception as e:
            self._stack.release(number)
            print('macshot-app: cannot show thumbnail (%s); saving directly' % e, flush=True)
            if final_path:
                return files.commit_file(temp_path, final_path)
            self.app.copy_image_to_clipboard(temp_path)
            files.discard_file(temp_path)
            return None
        self._items[number] = ctrl
        self.app.hold()
        ctrl.present()
        return ctrl

    def commit_pending(self):
        """Commit every thumbnail that can be committed (not those in Markup or mid-drag)."""
        # Top of each stack first, so nothing is restacked just before it goes away too.
        for ctrl in sorted(self._items.values(), key=lambda c: -c.stack_index):
            ctrl.commit_pending()

    def finished(self, ctrl):
        if self._items.pop(ctrl.number, None) is None:
            return
        released = self._stack.release(ctrl.number)
        if released is not None:
            monitor, _slot = released
            for key, slot in self._stack.compact(monitor):
                other = self._items.get(key)
                if other is not None:
                    other.restack(slot)
        self.app.release()

    def __len__(self):
        return len(self._items)

    def paths(self):
        return [c.model.temp_path for c in self._items.values()]


def is_inside(path, directory):
    path = os.path.realpath(path)
    directory = os.path.realpath(directory)
    return os.path.commonpath([path, directory]) == directory
