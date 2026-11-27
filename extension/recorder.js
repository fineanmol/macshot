// Screen recording for the ⌘⇧5 toolbar (PLAN §1.4 "Recording").
//
// Uses GNOME's own recorder, the D-Bus activated org.gnome.Shell.Screencast
// service (ScreencastArea + StopScreencast), the same way GNOME's
// ui/screenshot.js does. While recording:
//   - a stop button with the elapsed time sits in the top bar
//     (PanelMenu.Button, role 'macshot-recording'); clicking it stops;
//   - the `stop-recording` key (⌘⌃Esc, default Ctrl+Alt+Escape) is bound in
//     every action mode;
//   - with `show-clicks`, every mouse button press draws a fading ring on
//     global.stage (the screencast records the stage, so the ring is in the
//     video).
// When the recording stops the file is handed to macshot-app's floating
// thumbnail (ShowThumbnail), saved directly, put on the clipboard as a file
// or opened in the default video player, following `save-target` and
// `show-thumbnail` (see deliver()).
//
// API:
//   const r = new Recorder({extension, settings, onStateChanged, tempDir, format});
//   await r.start({monitor: 0});                         // whole display
//   await r.start({rect: {x, y, w, h}, monitor: 0});     // stage coords (logical px)
//   const finalPath = await r.stop();
//   r.isRecording; r.state; r.elapsedSeconds; r.destroy();
//
// States passed to onStateChanged(state, recorder):
//   'idle' → 'starting' → 'recording' → 'stopping' → 'idle'
//   'error' (then 'idle') when the service fails; recorder.lastError has it.

import Atk from 'gi://Atk';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Graphene from 'gi://Graphene';
import Meta from 'gi://Meta';
import Mtk from 'gi://Mtk';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';

import {fileName, joinPath, uniquePath, splitExt} from './naming.js';
import {MacshotSettings} from './settings.js';

Gio._promisify(Gio.File.prototype, 'move_async', 'move_finish');

const SCREENCAST_BUS = 'org.gnome.Shell.Screencast';
const SCREENCAST_PATH = '/org/gnome/Shell/Screencast';
const SCREENCAST_IFACE = 'org.gnome.Shell.Screencast';

const MACSHOT_BUS = 'io.github.fineanmol.Macshot';
const MACSHOT_PATH = '/io/github/fineanmol/Macshot';
const MACSHOT_IFACE = 'io.github.fineanmol.Macshot';

export const RECORDING_PREFIX = 'Screen Recording';
export const STOP_KEY = 'stop-recording';
export const PANEL_ROLE = 'macshot-recording';

const DEFAULT_FRAMERATE = 30;
const START_TIMEOUT_MS = 30000;   // service activation + GStreamer start
const STOP_TIMEOUT_MS = 60000;    // EOS flush of a long recording
const SHOW_THUMBNAIL_TIMEOUT_MS = 15000;
const CLICK_POLL_MS = 15;
// Above this size a finished recording is not copied into $XDG_RUNTIME_DIR
// (a tmpfs) for the thumbnail; it is saved straight to the save location.
const MAX_THUMBNAIL_TEMP_BYTES = 512 * 1024 * 1024;

// Mutter built-ins that GNOME Shell leaves to Mutter (no Shell handler) and
// that ship on our default stop key: cycle-panels is Ctrl+Alt+Escape. Mutter
// keeps one binding per combo, so while recording these are pointed at stop
// too, and restored afterwards.
const WM_KEYS_SCHEMA = 'org.gnome.desktop.wm.keybindings';
const SHADOWED_BUILTINS = ['cycle-panels', 'cycle-panels-backward'];

const BUTTON_MASK = Clutter.ModifierType.BUTTON1_MASK |
    Clutter.ModifierType.BUTTON2_MASK | Clutter.ModifierType.BUTTON3_MASK;

// The memfd VP8/WebM pipeline GNOME's recorder falls back to
// (screencastService.js "swenc-memfd-vp8-vp8enc"). The service prepends
// `capsfilter caps=video/x-raw,max-framerate=%F/1 !` and appends
// `! filesink location=…`, and substitutes %T (threads) and %F (framerate).
const VP8_VIDEO =
    'videoconvert chroma-mode=none dither=none matrix-mode=output-only n-threads=%T ! ' +
    'queue ! ' +
    'vp8enc cpu-used=16 max-quantizer=17 deadline=1 keyframe-mode=disabled threads=%T ' +
    'static-threshold=1000 buffer-size=20000 ! ' +
    'queue';

/**
 * A GStreamer source name usable inside a gst-launch string, or null.
 *
 * @param {string} name
 * @returns {string|null}
 */
export function safeDeviceName(name) {
    const n = String(name ?? '').trim();
    return /^[A-Za-z0-9_.:@+-]+$/.test(n) ? n : null;
}

/**
 * The `pipeline` option for org.gnome.Shell.Screencast.
 *
 * Without a microphone: GNOME's VP8/WebM software pipeline (forces .webm,
 * CONTRACTS.md decision 4). With one: the same video branch plus
 * `pulsesrc device=<mic> ! audioconvert ! audioresample ! opusenc` muxed into
 * the same webmmux (the service links its filesink after the last element of
 * the string, which is the named muxer).
 *
 * @param {object} [opts]
 * @param {string} [opts.microphone] - PulseAudio/PipeWire source name
 * @returns {string}
 */
export function buildPipeline({microphone = ''} = {}) {
    const mic = safeDeviceName(microphone);
    if (!mic)
        return `${VP8_VIDEO} ! webmmux`;
    return `${VP8_VIDEO} ! mux. ` +
        `pulsesrc device=${mic} do-timestamp=true ! queue ! audioconvert ! audioresample ! ` +
        'opusenc ! queue ! mux. ' +
        'webmmux name=mux';
}

/**
 * Microphones for the Options menu: [{name, description}] from GNOME Shell's
 * own Gvc mixer, without monitor sources. Empty when the mixer isn't ready.
 *
 * @returns {Promise<Array<{name: string, description: string}>>}
 */
export async function listMicrophones() {
    let control;
    try {
        const Volume = await import('resource:///org/gnome/shell/ui/status/volume.js');
        control = Volume.getMixerControl();
    } catch (e) {
        console.warn(`macshot: no mixer control: ${e.message}`);
        return [];
    }
    const out = [];
    for (const src of control.get_sources?.() ?? []) {
        const name = src.get_name?.() ?? '';
        if (!name || name.endsWith('.monitor'))
            continue;
        out.push({name, description: src.get_description?.() || name});
    }
    return out;
}

function dbusCall(bus, path, iface, method, params, replyType, timeout, cancellable,
    autoStart = true) {
    return new Promise((resolve, reject) => {
        Gio.DBus.session.call(bus, path, iface, method, params,
            replyType ? new GLib.VariantType(replyType) : null,
            autoStart ? Gio.DBusCallFlags.NONE : Gio.DBusCallFlags.NO_AUTO_START,
            timeout, cancellable, (conn, res) => {
                try {
                    resolve(conn.call_finish(res));
                } catch (e) {
                    reject(e);
                }
            });
    });
}

const MOD_ALIASES = {
    primary: 'control', ctrl: 'control', control: 'control', mod1: 'alt', alt: 'alt',
    shift: 'shift', super: 'super', mod4: 'super', meta: 'meta', hyper: 'hyper',
};

/**
 * Canonical form of a GTK accelerator for comparisons:
 * `<Primary><Alt>Escape` and `<Alt><Control>escape` → `alt+control+escape`.
 *
 * @param {string} accel
 * @returns {string}
 */
export function normalizeAccel(accel) {
    const mods = [];
    const key = String(accel ?? '').replace(/<([^>]+)>/g, (_m, mod) => {
        const m = mod.toLowerCase();
        mods.push(MOD_ALIASES[m] ?? m);
        return '';
    }).trim().toLowerCase();
    return [...new Set(mods)].sort().concat(key).join('+');
}

function formatElapsed(seconds) {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor(seconds / 60) % 60;
    const s = seconds % 60;
    const ss = String(s).padStart(2, '0');
    return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`;
}

function fileSize(path) {
    try {
        return Gio.File.new_for_path(path)
            .query_info('standard::size', Gio.FileQueryInfoFlags.NONE, null).get_size();
    } catch {
        return -1;
    }
}

function freeBytes(dir) {
    try {
        return Gio.File.new_for_path(dir)
            .query_filesystem_info('filesystem::free', null)
            .get_attribute_uint64('filesystem::free');
    } catch {
        return 0;
    }
}

/** Top-bar stop button: stop icon + elapsed time. */
const StopButton = GObject.registerClass(
class MacshotStopButton extends PanelMenu.Button {
    _init(onStop) {
        super._init(0.5, 'Stop Recording', true);
        this._onStop = onStop;
        // GNOME's own recording indicator style (red pill).
        this.add_style_class_name('screen-recording-indicator');
        this.accessible_role = Atk.Role.PUSH_BUTTON;
        const box = new St.BoxLayout({style_class: 'macshot-recording-box'});
        this._label = new St.Label({
            text: '0:00',
            y_align: Clutter.ActorAlign.CENTER,
        });
        box.add_child(this._label);
        box.add_child(new St.Icon({
            icon_name: 'screencast-stop-symbolic',
            fallback_icon_name: 'media-playback-stop-symbolic',
            style_class: 'system-status-icon',
        }));
        this.add_child(box);

        const click = new Clutter.ClickGesture();
        click.set_recognize_on_press(true);
        click.connect('recognize', () => this._onStop?.());
        this.add_action(click);

        this.connect('key-press-event', (_a, event) => {
            const sym = event.get_key_symbol();
            if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter ||
                sym === Clutter.KEY_space) {
                this._onStop?.();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
    }

    setElapsed(seconds) {
        this._label.text = formatElapsed(seconds);
    }

    get labelText() {
        return this._label.text;
    }

    destroy() {
        this._onStop = null;
        super.destroy();
    }
});

/** Draws a ring at every mouse button press while active. */
class ClickRings {
    constructor() {
        this._sourceId = 0;
        this._lastMask = 0;
        this._rings = new Set();
        this.count = 0;
    }

    start() {
        if (this._sourceId)
            return;
        // Polling the seat state catches presses that go to Wayland clients
        // too; stage events only see presses on shell actors.
        this._lastMask = global.get_pointer()[2] & BUTTON_MASK;
        this._sourceId = GLib.timeout_add(GLib.PRIORITY_HIGH, CLICK_POLL_MS, () => {
            const [x, y, mods] = global.get_pointer();
            const mask = mods & BUTTON_MASK;
            if (mask & ~this._lastMask)
                this.ring(x, y);
            this._lastMask = mask;
            return GLib.SOURCE_CONTINUE;
        });
        GLib.Source.set_name_by_id(this._sourceId, '[macshot] click rings');
    }

    stop() {
        if (this._sourceId)
            GLib.source_remove(this._sourceId);
        this._sourceId = 0;
        for (const r of this._rings)
            r.destroy();
        this._rings.clear();
    }

    ring(x, y) {
        const size = 52;
        const ring = new St.Widget({
            style: 'border: 3px solid rgba(30, 30, 30, 0.8);' +
                `border-radius: ${size / 2}px;` +
                'background-color: rgba(0, 0, 0, 0.1);',
            width: size,
            height: size,
            x: Math.round(x - size / 2),
            y: Math.round(y - size / 2),
            reactive: false,
            pivot_point: new Graphene.Point({x: 0.5, y: 0.5}),
            scale_x: 0.5,
            scale_y: 0.5,
            opacity: 255,
        });
        Shell.util_set_hidden_from_pick(ring, true);
        global.stage.add_child(ring);
        this._rings.add(ring);
        this.count++;
        ring.ease({
            scale_x: 1,
            scale_y: 1,
            duration: 250,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            onComplete: () => {
                if (!this._rings.has(ring))
                    return;
                ring.ease({
                    opacity: 0,
                    duration: 450,
                    mode: Clutter.AnimationMode.EASE_IN_QUAD,
                    onComplete: () => {
                        if (this._rings.delete(ring))
                            ring.destroy();
                    },
                });
            },
        });
    }
}

/**
 * The service names a recording made with a custom `pipeline` option
 * `<stem>.undefined` (its pipeline config has no fileExtension). It answers
 * ScreencastArea once the pipeline is PLAYING, so filesink already holds the
 * file open: renaming it within the same folder keeps the recording going
 * into the renamed file. Returns the new path, or `path` when it already has
 * the extension or can't be renamed.
 *
 * @param {string} path
 * @param {string} ext - without the dot
 * @returns {string}
 */
export function renameToExt(path, ext) {
    const dir = GLib.path_get_dirname(path);
    const [stem, cur] = splitExt(GLib.path_get_basename(path));
    if (!ext || cur === `.${ext}`)
        return path;
    const dest = joinPath(dir, `${stem}.${ext}`);
    try {
        Gio.File.new_for_path(path).move(Gio.File.new_for_path(dest),
            Gio.FileCopyFlags.NOFOLLOW_SYMLINKS, null, null);
        return dest;
    } catch (e) {
        console.warn(`macshot: cannot rename ${path} to .${ext}: ${e.message}`);
        return path;
    }
}

export class Recorder {
    /**
     * @param {object} opts
     * @param {object} opts.extension - the Extension (getSettings(), optional
     *   .macshotSettings and .capturer)
     * @param {MacshotSettings|Gio.Settings} [opts.settings]
     * @param {(state: string, recorder: Recorder) => void} [opts.onStateChanged]
     * @param {string} [opts.tempDir] - where the service writes while recording
     *   (default ~/.cache/macshot/recordings: on disk, not the tmpfs)
     * @param {'webm'|'auto'} [opts.format='webm'] - 'auto' lets GNOME pick
     *   (H.264/MP4 when a hardware or openh264 encoder exists); ignored when a
     *   microphone is set (that needs our own WebM pipeline)
     */
    constructor({extension, settings, onStateChanged = null, tempDir = null,
        format = 'webm'} = {}) {
        this._extension = extension ?? null;
        const s = settings ?? extension?.macshotSettings ?? extension?.getSettings?.();
        // Duck-typed: the extension's MacshotSettings may come from another
        // module instance (e.g. a test importing this file by another URL).
        this._settings = s && s.gsettings && typeof s.ensureLocation === 'function'
            ? s : new MacshotSettings(s);
        this._gsettings = this._settings.gsettings;
        this._onStateChanged = onStateChanged;
        this._tempDir = tempDir ?? joinPath(GLib.get_user_cache_dir(), 'macshot/recordings');
        this._format = format;
        this._cancellable = new Gio.Cancellable();

        this._state = 'idle';
        this._button = null;
        this._tickId = 0;
        this._keyBound = false;
        this._hijacked = [];
        this._clicks = null;
        this._errorSub = 0;
        this._nameWatch = 0;
        this._job = null;
        this.lastError = null;
        this.lastPath = null;
        this._destroyed = false;
    }

    // ------------------------------------------------------------ public

    get isRecording() {
        return this._state === 'recording';
    }

    /** 'idle' | 'starting' | 'recording' | 'stopping' | 'error' */
    get state() {
        return this._state;
    }

    get elapsedSeconds() {
        if (!this._job?.startedUs)
            return 0;
        return Math.floor((GLib.get_monotonic_time() - this._job.startedUs) / 1e6);
    }

    /** The click-ring counter (tests). */
    get clickCount() {
        return this._clicks?.count ?? this._lastClickCount ?? 0;
    }

    /** The top-bar button while recording (tests). */
    get stopButton() {
        return this._button;
    }

    /**
     * Starts recording a display or a rectangle.
     *
     * @param {object} opts
     * @param {number} [opts.monitor] - Main.layoutManager.monitors index
     * @param {{x: number, y: number, w: number, h: number}} [opts.rect] -
     *   stage coordinates (logical px); clamped to the stage
     * @param {boolean} [opts.drawCursor] - default: `show-cursor`
     * @param {boolean} [opts.showClicks] - default: `show-clicks`
     * @param {string} [opts.microphone] - default: `microphone`
     * @param {number} [opts.framerate=30]
     * @returns {Promise<string>} the path the service records to
     */
    async start({monitor, rect = null, drawCursor, showClicks, microphone,
        framerate = DEFAULT_FRAMERATE} = {}) {
        if (this._destroyed)
            throw new Error('Recorder destroyed');
        if (this._state !== 'idle' && this._state !== 'error')
            throw new Error(`Recorder busy (${this._state})`);

        const area = this._resolveArea(monitor, rect);
        const date = new Date();
        const mic = microphone ?? this._gsettings.get_string('microphone');
        const job = {
            area,
            monitor: area.monitor,
            date,
            drawCursor: drawCursor ?? this._settings.showCursor,
            showClicks: showClicks ?? this._gsettings.get_boolean('show-clicks'),
            microphone: safeDeviceName(mic) ?? '',
            framerate,
            path: null,
            startedUs: 0,
        };
        if (mic && !job.microphone)
            console.warn(`macshot: ignoring unusable microphone name ${JSON.stringify(mic)}`);
        this._job = job;
        this.lastError = null;
        this._setState('starting');

        // As with screenshots, a pending thumbnail is saved (and hidden) first
        // so it isn't in the recording.
        dbusCall(MACSHOT_BUS, MACSHOT_PATH, MACSHOT_IFACE, 'CommitPending', null, null,
            2000, null, false).catch(() => {});

        try {
            GLib.mkdir_with_parents(this._tempDir, 0o700);
            this._watchService();
            job.path = await this._callStart(job);
            if (this._job !== job || this._destroyed) {
                // destroy() or stop() ran meanwhile: StopScreencast was sent there.
                return job.path;
            }
            job.startedUs = GLib.get_monotonic_time();
            this.lastPath = job.path;
            this._showUi(job);
            this._setState('recording');
            return job.path;
        } catch (e) {
            if (this._job === job)
                this._job = null;
            await this._abortStart();
            this._teardownUi();
            this._unwatchService();
            this.lastError = e;
            this._setState('error');
            this._setState('idle');
            throw e;
        }
    }

    /**
     * Stops the recording and delivers the file.
     *
     * @returns {Promise<string|null>} the final path (null when nothing was
     *   recorded)
     */
    async stop() {
        const job = this._job;
        if (!job || this._state !== 'recording')
            return null;
        this._setState('stopping');
        this._teardownUi();
        let ok = false;
        try {
            const [success] = (await dbusCall(SCREENCAST_BUS, SCREENCAST_PATH,
                SCREENCAST_IFACE, 'StopScreencast', null, '(b)', STOP_TIMEOUT_MS,
                null, false)).deepUnpack();
            ok = success;
        } catch (e) {
            console.warn(`macshot: StopScreencast failed: ${e.message}`);
        }
        this._unwatchService();
        if (this._job === job)
            this._job = null;
        if (!ok)
            console.warn('macshot: the recorder reported a failed stop; delivering what was written');
        let final = null;
        try {
            final = await this.deliver(job);
        } catch (e) {
            logError(e, 'macshot: delivering recording');
            this.lastError = e;
        }
        if (this._destroyed)
            this._state = 'idle'; // no listener any more
        else
            this._setState('idle');
        return final;
    }

    /**
     * Stops any recording (its file is still delivered) and removes the UI.
     */
    destroy() {
        if (this._destroyed)
            return;
        const wasRecording = this._state === 'recording';
        const starting = this._state === 'starting';
        if (wasRecording) {
            this.stop().catch(e => logError(e, 'macshot: stopping on destroy'));
        } else if (starting) {
            // The start reply is still pending; ask the service to stop
            // anyway (it answers false if nothing runs for us).
            this._job = null;
            dbusCall(SCREENCAST_BUS, SCREENCAST_PATH, SCREENCAST_IFACE, 'StopScreencast',
                null, '(b)', STOP_TIMEOUT_MS, null, false).catch(() => {});
        }
        this._destroyed = true;
        this._teardownUi();
        if (!wasRecording)
            this._unwatchService();
        this._onStateChanged = null;
    }

    // --------------------------------------------------------- internals

    _setState(state) {
        if (this._state === state)
            return;
        this._state = state;
        try {
            this._onStateChanged?.(state, this);
        } catch (e) {
            logError(e, 'macshot: recorder state-changed handler');
        }
    }

    _resolveArea(monitor, rect) {
        const monitors = Main.layoutManager.monitors;
        if (rect) {
            const sw = global.stage.width;
            const sh = global.stage.height;
            let x = Math.round(rect.x);
            let y = Math.round(rect.y);
            let w = Math.round(rect.w ?? rect.width);
            let h = Math.round(rect.h ?? rect.height);
            const x2 = Math.min(sw, x + w);
            const y2 = Math.min(sh, y + h);
            x = Math.max(0, x);
            y = Math.max(0, y);
            w = x2 - x;
            h = y2 - y;
            // Even sizes: VP8/H.264 with 4:2:0 chroma want them.
            w -= w % 2;
            h -= h % 2;
            if (w < 2 || h < 2)
                throw new Error(`Recording area too small: ${w}×${h}`);
            let index = Number.isInteger(monitor) && monitors[monitor] ? monitor : -1;
            if (index < 0) {
                index = global.display.get_monitor_index_for_rect(
                    new Mtk.Rectangle({x, y, width: w, height: h}));
            }
            return {x, y, w, h, monitor: index};
        }
        const index = Number.isInteger(monitor) && monitors[monitor]
            ? monitor : Main.layoutManager.currentMonitor?.index ?? Main.layoutManager.primaryIndex;
        const m = monitors[index];
        if (!m)
            throw new Error(`No monitor ${monitor}`);
        return {x: m.x, y: m.y, w: m.width, h: m.height, monitor: index};
    }

    _pipelineFor(job) {
        if (job.microphone)
            return buildPipeline({microphone: job.microphone});
        if (this._format === 'auto')
            return null;
        return buildPipeline();
    }

    // A start that timed out leaves the service's per-client recorder in
    // place (every later call would fail with ALREADY_RECORDING);
    // StopScreencast removes it. Harmless when nothing runs.
    async _abortStart() {
        try {
            await dbusCall(SCREENCAST_BUS, SCREENCAST_PATH, SCREENCAST_IFACE, 'StopScreencast',
                null, '(b)', 5000, null, false);
        } catch {
            // service gone: nothing to free
        }
    }

    async _callStart(job, nRetries = 0) {
        const stem = joinPath(this._tempDir,
            `recording-${GLib.get_real_time()}`).replaceAll('%', '%%');
        const options = {
            'draw-cursor': new GLib.Variant('b', !!job.drawCursor),
            'framerate': new GLib.Variant('i', job.framerate),
        };
        const pipeline = this._pipelineFor(job);
        if (pipeline)
            options['pipeline'] = new GLib.Variant('s', pipeline);
        const {x, y, w, h} = job.area;
        try {
            const reply = await dbusCall(SCREENCAST_BUS, SCREENCAST_PATH, SCREENCAST_IFACE,
                'ScreencastArea',
                new GLib.Variant('(iiiisa{sv})', [x, y, w, h, stem, options]),
                '(bs)', START_TIMEOUT_MS, this._cancellable);
            const [success, path] = reply.deepUnpack();
            if (!success)
                throw new Error('Screencast service refused to start');
            job.ext = pipeline ? 'webm' : (splitExt(path)[1].slice(1) || 'webm');
            return renameToExt(path, job.ext);
        } catch (e) {
            // As in screenshot.js: a crash during startup blocklists the
            // pipeline that crashed, so retrying picks the next one.
            if (e.matches?.(Gio.DBusError, Gio.DBusError.NO_REPLY) && nRetries < 2)
                return this._callStart(job, nRetries + 1);
            // Our custom pipeline has no fallback inside the service: a
            // microphone that fails (missing pulsesrc, gone device) falls back
            // to video only.
            if (job.microphone && !job.micFailed) {
                console.warn(`macshot: recording with microphone ${job.microphone} failed ` +
                    `(${e.message}); recording video only`);
                await this._abortStart();
                job.micFailed = true;
                job.microphone = '';
                return this._callStart(job, nRetries);
            }
            throw e;
        }
    }

    _watchService() {
        if (!this._errorSub) {
            this._errorSub = Gio.DBus.session.signal_subscribe(SCREENCAST_BUS, SCREENCAST_IFACE,
                'Error', SCREENCAST_PATH, null, Gio.DBusSignalFlags.NONE,
                (_c, _sender, _path, _iface, _signal, params) => {
                    const [name, message] = params.deepUnpack();
                    this._onServiceFailed(`${name}: ${message}`);
                });
        }
        if (!this._nameWatch) {
            this._nameWatch = Gio.bus_watch_name(Gio.BusType.SESSION, SCREENCAST_BUS,
                Gio.BusNameWatcherFlags.NONE, null, () => {
                    if (this._state === 'recording')
                        this._onServiceFailed('screencast service vanished');
                });
        }
    }

    _unwatchService() {
        if (this._errorSub)
            Gio.DBus.session.signal_unsubscribe(this._errorSub);
        this._errorSub = 0;
        if (this._nameWatch)
            Gio.bus_unwatch_name(this._nameWatch);
        this._nameWatch = 0;
    }

    _onServiceFailed(message) {
        // The Error signal is broadcast; ignore it unless we are recording.
        // While stopping, stop() handles the outcome itself.
        if (this._state !== 'recording')
            return;
        const job = this._job;
        console.warn(`macshot: recording failed: ${message}`);
        this.lastError = new Error(message);
        this._teardownUi();
        this._unwatchService();
        this._job = null;
        this._setState('error');
        // Deliver whatever reached the disk (a partly written WebM still plays).
        const done = () => {
            if (!this._destroyed)
                this._setState('idle');
        };
        if (job && fileSize(job.path) > 0)
            this.deliver(job).catch(e => logError(e, 'macshot: delivering failed recording')).finally(done);
        else
            done();
    }

    _showUi(job) {
        this._button = new StopButton(() => {
            this.stop().catch(e => logError(e, 'macshot: stop'));
        });
        try {
            Main.panel.addToStatusArea(PANEL_ROLE, this._button, 0, 'right');
        } catch (e) {
            logError(e, 'macshot: adding the stop button');
        }
        this._tickId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => {
            this._button?.setElapsed(this.elapsedSeconds);
            return GLib.SOURCE_CONTINUE;
        });
        GLib.Source.set_name_by_id(this._tickId, '[macshot] recording timer');

        if (this._gsettings.get_strv(STOP_KEY).length > 0) {
            const action = Main.wm.addKeybinding(STOP_KEY, this._gsettings,
                Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, Shell.ActionMode.ALL, () => {
                    this.stop().catch(e => logError(e, 'macshot: stop'));
                });
            if (action === Meta.KeyBindingAction.NONE)
                console.warn(`macshot: could not bind ${STOP_KEY}`);
            else
                this._keyBound = true;
            this._hijackShadowedBuiltins();
        }

        if (job.showClicks) {
            this._clicks = new ClickRings();
            this._clicks.start();
        }
    }

    _teardownUi() {
        if (this._tickId)
            GLib.source_remove(this._tickId);
        this._tickId = 0;
        if (this._button) {
            // addToStatusArea registered it; destroying the button removes
            // the statusArea entry through its 'destroy' handler.
            this._button.destroy();
            if (Main.panel.statusArea[PANEL_ROLE])
                delete Main.panel.statusArea[PANEL_ROLE];
        }
        this._button = null;
        if (this._keyBound)
            Main.wm.removeKeybinding(STOP_KEY);
        this._keyBound = false;
        this._restoreShadowedBuiltins();
        if (this._clicks) {
            this._lastClickCount = this._clicks.count;
            this._clicks.stop();
        }
        this._clicks = null;
    }

    _hijackShadowedBuiltins() {
        const ours = new Set(this._gsettings.get_strv(STOP_KEY).map(normalizeAccel));
        let wm;
        try {
            wm = new Gio.Settings({schema_id: WM_KEYS_SCHEMA});
        } catch {
            return;
        }
        for (const name of SHADOWED_BUILTINS) {
            let accels;
            try {
                accels = wm.get_strv(name);
            } catch {
                continue;
            }
            if (!accels.some(a => ours.has(normalizeAccel(a))))
                continue;
            const ok = Meta.keybindings_set_custom_handler(name, () => {
                this.stop().catch(e => logError(e, 'macshot: stop'));
            });
            if (ok) {
                Main.wm.allowKeybinding(name, Shell.ActionMode.ALL);
                this._hijacked.push(name);
            }
        }
    }

    _restoreShadowedBuiltins() {
        for (const name of this._hijacked) {
            try {
                // null restores Mutter's default handler.
                Meta.keybindings_set_custom_handler(name, null);
            } catch (e) {
                // Leave a no-op rather than a handler pointing at us.
                Meta.keybindings_set_custom_handler(name, () => {});
                console.warn(`macshot: restoring ${name}: ${e.message}`);
            }
            Main.wm.allowKeybinding(name, Shell.ActionMode.NONE);
        }
        this._hijacked = [];
    }

    _finalPath(job) {
        const dir = this._settings.ensureLocation();
        const base = fileName({
            prefix: RECORDING_PREFIX,
            includeDate: this._settings.includeDate,
            date: job.date,
            ext: job.ext ?? 'webm',
        });
        return uniquePath(dir, base, p => GLib.file_test(p, GLib.FileTest.EXISTS));
    }

    /**
     * Moves the finished recording where `save-target` / `show-thumbnail`
     * say. Exposed for tests.
     *
     * @param {object} job - {path, monitor, date, ext}
     * @returns {Promise<string|null>}
     */
    async deliver(job) {
        const src = job.path;
        if (!src || fileSize(src) <= 0) {
            console.warn(`macshot: recording ${src} is empty or missing`);
            return null;
        }
        const final = this._finalPath(job);
        const target = this._gsettings.get_string('save-target');

        if (target === 'file' && this._settings.showThumbnail) {
            const shown = await this._showThumbnail(job, final);
            if (shown)
                return final;
        }

        await this._move(src, final);
        if (target === 'clipboard') {
            const uri = `${Gio.File.new_for_path(final).get_uri()}\r\n`;
            St.Clipboard.get_default().set_content(St.ClipboardType.CLIPBOARD,
                'text/uri-list', new GLib.Bytes(new TextEncoder().encode(uri)));
        } else if (target === 'preview') {
            // Markup edits images; a recording opens in the default player.
            try {
                Gio.app_info_launch_default_for_uri(Gio.File.new_for_path(final).get_uri(),
                    global.create_app_launch_context(0, -1));
            } catch (e) {
                console.warn(`macshot: cannot open ${final}: ${e.message}`);
            }
        }
        return final;
    }

    async _move(src, dest) {
        await Gio.File.new_for_path(src).move_async(Gio.File.new_for_path(dest),
            Gio.FileCopyFlags.NONE, GLib.PRIORITY_DEFAULT, null, null);
    }

    // The app only accepts temp files inside $XDG_RUNTIME_DIR/macshot (it
    // moves them later), so the recording is moved there first when it fits.
    async _showThumbnail(job, final) {
        const src = job.path;
        const monitor = job.monitor;
        const runtime = joinPath(GLib.get_user_runtime_dir(), 'macshot');
        GLib.mkdir_with_parents(runtime, 0o700);
        const size = fileSize(src);
        if (size > MAX_THUMBNAIL_TEMP_BYTES || size * 2 > freeBytes(runtime))
            return false;
        let temp = src;
        if (!src.startsWith(`${runtime}/`)) {
            // Normally already `<stem>.webm` (renameToExt); keep the extension right anyway.
            const [stem] = splitExt(GLib.path_get_basename(src));
            temp = joinPath(runtime, `${stem}.${job.ext ?? 'webm'}`);
            try {
                await this._move(src, temp);
            } catch (e) {
                console.warn(`macshot: cannot stage recording for the thumbnail: ${e.message}`);
                return false;
            }
        }
        try {
            await dbusCall(MACSHOT_BUS, MACSHOT_PATH, MACSHOT_IFACE, 'ShowThumbnail',
                new GLib.Variant('(ssi)', [temp, final, monitor ?? -1]), null,
                SHOW_THUMBNAIL_TIMEOUT_MS, null);
            return true;
        } catch (e) {
            console.warn(`macshot: ShowThumbnail failed for the recording (${e.message}); saving directly`);
            if (GLib.file_test(temp, GLib.FileTest.EXISTS)) {
                try {
                    await this._move(temp, final);
                } catch (moveErr) {
                    console.warn(`macshot: moving ${temp} failed: ${moveErr.message}`);
                }
            }
            // Either moved now, or the app took the file (a reply timeout).
            return true;
        }
    }
}
