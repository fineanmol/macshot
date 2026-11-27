"""Pure geometry for the floating thumbnail: preview size, gesture classification, stacking.

No gi imports.
"""

import math

# macOS's thumbnail is roughly this size on a 100 % display.
MAX_PREVIEW_W = 240
MAX_PREVIEW_H = 160
MIN_PREVIEW_SIDE = 48

# Transparent margin around the card for its drop shadow (logical px).
SHADOW_MARGIN = 14

# Gesture tuning.
DRAG_DECIDE_DISTANCE = 6        # px of travel before a press becomes a swipe or a drag-out
SWIPE_RATIO = 1.5               # |dx| must exceed this × |dy| to read as a swipe right
SWIPE_DISMISS_FRACTION = 0.3    # fraction of the card width that dismisses on release
SWIPE_DISMISS_MIN = 48          # but never less than this many px


def preview_size(image_w, image_h, max_w=MAX_PREVIEW_W, max_h=MAX_PREVIEW_H,
                 min_side=MIN_PREVIEW_SIDE):
    """Size of the preview card for an image, keeping its aspect ratio.

    The image is scaled down (never up) to fit ``max_w`` × ``max_h``. Very thin captures keep a
    minimum side so the card stays grabbable; the picture inside is letterboxed then.
    """
    if image_w <= 0 or image_h <= 0:
        return (max_w, max_h)
    scale = min(max_w / image_w, max_h / image_h, 1.0)
    w = max(1, int(round(image_w * scale)))
    h = max(1, int(round(image_h * scale)))
    return (max(w, min_side), max(h, min_side))


def window_size(card_w, card_h, margin=SHADOW_MARGIN):
    return (card_w + 2 * margin, card_h + 2 * margin)


def classify_drag(dx, dy, decide_distance=DRAG_DECIDE_DISTANCE, ratio=SWIPE_RATIO):
    """Classify a pointer drag from its offset.

    Returns ``None`` while undecided (too little travel), ``'swipe'`` for a mostly horizontal
    movement to the right, otherwise ``'dnd'`` (drag the file out).
    """
    if math.hypot(dx, dy) < decide_distance:
        return None
    if dx > 0 and dx >= ratio * abs(dy):
        return 'swipe'
    return 'dnd'


def swipe_offset(dx):
    """Horizontal offset of the card while swiping: follows the pointer, never left of home."""
    return max(0.0, float(dx))


def swipe_dismisses(dx, card_w, fraction=SWIPE_DISMISS_FRACTION, minimum=SWIPE_DISMISS_MIN):
    """Whether releasing a swipe at offset ``dx`` dismisses (and saves) the thumbnail."""
    return dx >= max(minimum, card_w * fraction)


def swipe_opacity(dx, card_w):
    """Card opacity during a swipe: fades to 0.3 as it nears its own width."""
    if card_w <= 0:
        return 1.0
    return max(0.3, 1.0 - 0.7 * min(1.0, max(0.0, dx) / card_w))


def ease_out_cubic(t):
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


class StackAllocator:
    """Stack slots per monitor: 0 is the bottom-most thumbnail, 1 sits above it, and so on.

    A new thumbnail takes the lowest free slot on its monitor, so gaps left by dismissed ones are
    reused before the stack grows.
    """

    def __init__(self):
        self._slots = {}  # monitor -> {slot: key}

    def allocate(self, monitor, key):
        used = self._slots.setdefault(monitor, {})
        slot = 0
        while slot in used:
            slot += 1
        used[slot] = key
        return slot

    def release(self, key):
        for monitor, used in self._slots.items():
            for slot, k in list(used.items()):
                if k == key:
                    del used[slot]
                    return (monitor, slot)
        return None

    def compact(self, monitor):
        """Close gaps on ``monitor``. Returns ``[(key, new_slot)]`` for thumbnails that moved."""
        used = self._slots.get(monitor, {})
        moved = []
        new = {}
        for new_slot, old_slot in enumerate(sorted(used)):
            key = used[old_slot]
            new[new_slot] = key
            if new_slot != old_slot:
                moved.append((key, new_slot))
        self._slots[monitor] = new
        return moved

    def slot_of(self, key):
        for monitor, used in self._slots.items():
            for slot, k in used.items():
                if k == key:
                    return (monitor, slot)
        return None

    def count(self, monitor):
        return len(self._slots.get(monitor, {}))
