"""Poster frame and duration of a recording, read with GStreamer (gi ``Gst``).

``filesrc ! decodebin ! videoconvert ! videoscale ! video/x-raw,format=RGBA ! appsink``: the
pipeline is prerolled (PAUSED), so the appsink holds the first decoded frame without playing the
file. The frame is scaled to fit the requested box by ``videoscale`` itself.
"""

import gi

gi.require_version('Gst', '1.0')
gi.require_version('Gdk', '4.0')
from gi.repository import Gdk, GLib, Gst

PREROLL_TIMEOUT_NS = 5 * Gst.SECOND if hasattr(Gst, 'SECOND') else 5_000_000_000

_initialised = False


def _ensure_init():
    global _initialised
    if not _initialised:
        Gst.init(None)
        _initialised = True


def _fit(w, h, max_w, max_h):
    scale = min(max_w / w, max_h / h, 1.0)
    return max(2, int(round(w * scale)) // 2 * 2), max(2, int(round(h * scale)) // 2 * 2)


class Poster:
    """``texture`` (Gdk.MemoryTexture), the video's natural ``width``/``height`` and
    ``duration`` in nanoseconds (None when the container doesn't say)."""

    def __init__(self, texture, width, height, duration):
        self.texture = texture
        self.width = width
        self.height = height
        self.duration = duration


def _caps_size(caps):
    s = caps.get_structure(0)
    ok_w, w = s.get_int('width')
    ok_h, h = s.get_int('height')
    if not (ok_w and ok_h) or w <= 0 or h <= 0:
        raise RuntimeError('video has no size')
    return w, h


def _query_duration(pipeline):
    ok, duration = pipeline.query_duration(Gst.Format.TIME)
    if ok and duration > 0:
        return duration
    return None


def _preroll(path, caps_string):
    """Build and preroll the pipeline; returns (pipeline, sample). Caller sets it to NULL."""
    desc = ('filesrc name=src ! decodebin ! videoconvert ! videoscale ! %s ! '
            'appsink name=sink sync=false max-buffers=1 drop=true' % caps_string)
    pipeline = Gst.parse_launch(desc)
    pipeline.get_by_name('src').set_property('location', path)
    sink = pipeline.get_by_name('sink')
    try:
        if pipeline.set_state(Gst.State.PAUSED) == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError(_bus_error(pipeline) or 'cannot decode %s' % path)
        ret, _state, _pending = pipeline.get_state(PREROLL_TIMEOUT_NS)
        if ret == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError(_bus_error(pipeline) or 'cannot decode %s' % path)
        if ret != Gst.StateChangeReturn.SUCCESS:
            # Still ASYNC after the timeout (a stalled decoder): never block the main loop on
            # pull-preroll, which would wait forever.
            raise RuntimeError('timed out decoding %s' % path)
        sample = sink.emit('try-pull-preroll', 0)
        if sample is None:
            raise RuntimeError(_bus_error(pipeline) or 'no video frame in %s' % path)
        return pipeline, sample
    except BaseException:
        pipeline.set_state(Gst.State.NULL)
        raise


def _bus_error(pipeline):
    bus = pipeline.get_bus()
    msg = bus.pop_filtered(Gst.MessageType.ERROR) if bus is not None else None
    if msg is None:
        return None
    err, _debug = msg.parse_error()
    return err.message


def load_poster(path, max_w, max_h):
    """First frame of ``path`` scaled to fit ``max_w`` × ``max_h`` (never up), plus metadata.

    Raises RuntimeError (or GLib.Error) when the file can't be decoded.
    """
    _ensure_init()
    # First pass at the natural size only to learn it (and the duration); the frame we keep is
    # scaled inside the pipeline so a 3440×1440 recording never round-trips at full size twice.
    pipeline, sample = _preroll(path, 'video/x-raw,format=RGBA,pixel-aspect-ratio=1/1')
    try:
        width, height = _caps_size(sample.get_caps())
        duration = _query_duration(pipeline)
    finally:
        pipeline.set_state(Gst.State.NULL)

    tw, th = _fit(width, height, max_w, max_h)
    if (tw, th) != (width, height):
        pipeline, sample = _preroll(
            path, 'video/x-raw,format=RGBA,pixel-aspect-ratio=1/1,width=%d,height=%d' % (tw, th))
        try:
            if duration is None:
                duration = _query_duration(pipeline)
        finally:
            pipeline.set_state(Gst.State.NULL)

    fw, fh = _caps_size(sample.get_caps())
    buf = sample.get_buffer()
    ok, info = buf.map(Gst.MapFlags.READ)
    if not ok:
        raise RuntimeError('cannot map the video frame')
    try:
        data = bytes(info.data)
    finally:
        buf.unmap(info)
    stride = len(data) // fh if fh else fw * 4
    if stride < fw * 4:
        raise RuntimeError('short video frame')
    texture = Gdk.MemoryTexture.new(fw, fh, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(data),
                                    stride)
    return Poster(texture, width, height, duration)
