// ⌘⇧5: the floating control bar (PLAN §1.4), plus the pieces ⌘⇧3/⌘⇧4 share with it:
//
//   new Toolbar({extension, settings, capturer, recorder?, onClosed?})
//       .open() / .close() / .destroy(), .active
//   runWithTimer(settings, fn, {rect, seconds}) → fn() after the on-screen countdown
//   cancelTimer()                               → cancels a running countdown (so do Esc and a click on it)
//   createCaptureView(capturer, settings, {timer}) → a Capturer view that honours the timer,
//       save-target (file / clipboard / preview) and show-cursor for every capture
//   deliverWithTarget(capturer, settings, bytes, opts) → capture.js deliver() + save-target
//
// The toolbar is one full-stage overlay (modal, like selection.js) holding the bar, the
// Options menu, the editable selection (dashed border, 8 handles, size label) and, in
// "entire screen" modes, a camera pointer and a display highlight. Window mode hands off to
// windowPicker.js; recording to recorder.js (loaded lazily, may be absent).

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {BUS_NAME, OBJECT_PATH, INTERFACE, waitForFrame} from './capture.js';
import {fileName, joinPath} from './naming.js';
import {dimRects, monitorIndexAt} from './selectionMath.js';
import {
    MODES, actionLabel, addRecent, applySaveTo, collapseHome, countdownSteps, cursorForHit,
    encodeSelection, encodeToolbarPosition, expandHome, handleCenters, hitTest,
    initialSelection, isRecordMode, isScreenMode, menuPlacement, microphoneItems, moveRect,
    needsSelection, normalizeMode, parseSources, pointInRect, rectBetween, resizeRect,
    saveToItems, sizeLabelPosition, sizeText, timerChoice, toRecorderRect, clampBox,
    toolbarPlacement,
} from './toolbarMath.js';

Gio._promisify(Shell.Screenshot.prototype, 'screenshot_area');
Gio._promisify(Shell.Screenshot.prototype, 'screenshot_stage_to_content');
Gio._promisify(Shell.Screenshot, 'composite_to_stream');

const HERE = GLib.path_get_dirname(GLib.filename_from_uri(import.meta.url)[0]);
const STYLESHEET = joinPath(HERE, 'toolbar.css');

const HANDLE_GRAB = 9;
const NEW_SELECTION_MIN = 4;
const TOOLTIP_DELAY_MS = 450;
const OPEN_MARKUP_TIMEOUT_MS = 15000;
const PICK_FOLDER_TITLE = 'Choose a Folder';

const MODE_INFO = {
    'capture-screen': {icon: 'screenshot-ui-display-symbolic', label: 'Capture Entire Screen'},
    'capture-window': {icon: 'screenshot-ui-window-symbolic', label: 'Capture Selected Window'},
    'capture-selection': {icon: 'screenshot-ui-area-symbolic', label: 'Capture Selected Portion'},
    'record-screen': {icon: 'screenshot-ui-display-symbolic', label: 'Record Entire Screen',
        record: true},
    'record-selection': {icon: 'screenshot-ui-area-symbolic', label: 'Record Selected Portion',
        record: true},
};

const TOGGLES = [
    {key: 'show-thumbnail', label: 'Show Floating Thumbnail'},
    {key: 'remember-selection', label: 'Remember Last Selection'},
    {key: 'show-cursor', label: 'Show Mouse Pointer'},
    {key: 'show-clicks', label: 'Show Mouse Clicks', recordOnly: true},
];

// ---------------------------------------------------------------------- settings access

function gsettingsOf(settings) {
    return settings?.gsettings ?? settings;
}

/** 'file', 'clipboard' or 'preview'. */
export function readSaveTarget(settings) {
    try {
        const t = gsettingsOf(settings).get_string('save-target');
        return t === 'clipboard' || t === 'preview' ? t : 'file';
    } catch {
        return 'file';
    }
}

function readTimer(settings) {
    try {
        return gsettingsOf(settings).get_int('timer');
    } catch {
        return 0;
    }
}

function readBool(settings, key) {
    try {
        return gsettingsOf(settings).get_boolean(key);
    } catch {
        return false;
    }
}

function toGBytes(data) {
    return data instanceof GLib.Bytes ? data : new GLib.Bytes(data);
}

function monitors() {
    return Main.layoutManager.monitors ?? [];
}

function monitorRect(m) {
    return {x: m.x, y: m.y, width: m.width, height: m.height};
}

function pointerMonitorIndex() {
    const [px, py] = global.get_pointer();
    return Math.max(0, monitorIndexAt(monitors(), px, py));
}

// ---------------------------------------------------------------------- timer

let _activeTimer = null;

/** Cancels the running countdown, if any; its capture doesn't happen. */
export function cancelTimer() {
    _activeTimer?.cancel();
}

/** True while a countdown is showing. */
export function timerRunning() {
    return !!_activeTimer;
}

/**
 * Grabs a bare Escape as a global accelerator until the returned function is called; each
 * press calls `onEscape`. Never throws: without the grab, Esc simply isn't intercepted.
 */
function grabEscape(onEscape) {
    let action = 0, name = null, id = 0;
    try {
        action = global.display.grab_accelerator('Escape', Meta.KeyBindingFlags.NONE);
        if (action) {
            name = Meta.external_binding_name_for_action(action);
            Main.wm.allowKeybinding(name, Shell.ActionMode.ALL);
            id = global.display.connect('accelerator-activated', (d, a) => {
                if (a === action)
                    onEscape();
            });
        }
    } catch (e) {
        console.warn(`macshot: cannot grab Esc for the countdown: ${e.message}`);
    }
    return () => {
        try {
            if (id)
                global.display.disconnect(id);
            if (action)
                global.display.ungrab_accelerator(action);
            if (name)
                Main.wm.allowKeybinding(name, Shell.ActionMode.NONE);
        } catch (e) {
            console.warn(`macshot: cannot release Esc: ${e.message}`);
        }
        id = action = 0;
        name = null;
    };
}

function makeCountdownActor() {
    const label = new St.Label({
        style: 'font-size: 72px; font-weight: bold; color: #ffffff;',
        x_align: Clutter.ActorAlign.CENTER,
        y_align: Clutter.ActorAlign.CENTER,
    });
    const box = new St.Bin({
        name: 'macshotCountdown',
        style: 'background-color: rgba(30, 30, 32, 0.82); border-radius: 22px;' +
            'min-width: 128px; min-height: 128px;',
        reactive: true, // a click on it cancels
        child: label,
    });
    return {box, label};
}

/**
 * Runs `fn` after the capture timer (the `timer` setting, or `seconds`), showing a
 * countdown in the middle of `rect` (default: the display under the pointer). Without a
 * timer, runs `fn` at once. The countdown is gone from the screen before `fn` runs.
 * Resolves to fn's result, or null when the countdown was cancelled (cancelTimer(), Esc, a
 * click on the countdown, or a newer countdown starting).
 *
 * @param {object} settings - MacshotSettings or Gio.Settings
 * @param {() => any} fn
 * @param {object} [opts]
 * @param {{x, y, width, height}} [opts.rect] - where the capture is
 * @param {number} [opts.seconds]
 * @returns {Promise<any>}
 */
export async function runWithTimer(settings, fn, {rect = null, seconds} = {}) {
    const secs = seconds ?? readTimer(settings);
    const steps = countdownSteps(secs);
    if (!steps.length)
        return fn();

    cancelTimer();
    const target = rect ?? monitorRect(monitors()[pointerMonitorIndex()] ??
        {x: 0, y: 0, width: global.stage.width, height: global.stage.height});
    const {box, label} = makeCountdownActor();
    Main.uiGroup.add_child(box);
    Main.uiGroup.set_child_above_sibling(box, null);

    let cancelled = false;
    let sourceId = 0;
    let wake = null;
    const timer = {
        cancel() {
            cancelled = true;
            if (sourceId)
                GLib.source_remove(sourceId);
            sourceId = 0;
            wake?.();
        },
    };
    _activeTimer = timer;
    box.connect('button-release-event', () => {
        timer.cancel();
        return Clutter.EVENT_STOP;
    });
    // Esc cancels the countdown, as on macOS. The countdown isn't modal (the user may be
    // opening a menu for the shot), so Esc is grabbed as a global accelerator just for it.
    const releaseEsc = grabEscape(() => timer.cancel());

    try {
        for (const n of steps) {
            if (cancelled)
                break;
            label.text = String(n);
            const [, w] = box.get_preferred_width(-1);
            const [, h] = box.get_preferred_height(w);
            const pos = clampBox(target.x + (target.width - w) / 2,
                target.y + (target.height - h) / 2, w, h,
                {x: 0, y: 0, width: global.stage.width, height: global.stage.height});
            box.set_position(pos.x, pos.y);
            // eslint-disable-next-line no-await-in-loop
            await new Promise(resolve => {
                wake = resolve;
                sourceId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1000, () => {
                    sourceId = 0;
                    resolve();
                    return GLib.SOURCE_REMOVE;
                });
            });
            wake = null;
        }
    } finally {
        releaseEsc();
        if (_activeTimer === timer)
            _activeTimer = null;
        box.destroy();
    }
    if (cancelled)
        return null;
    await waitForFrame(target);
    return fn();
}

// ---------------------------------------------------------------------- shooting & delivery

/**
 * PNG bytes (GLib.Bytes) of a stage rect at physical resolution; with `cursor`, the pointer
 * drawn in (Shell.Screenshot.screenshot_area can't do that).
 */
export async function shootRect(rect, {cursor = false} = {}) {
    const x = Math.round(rect.x), y = Math.round(rect.y);
    const w = Math.round(rect.width), h = Math.round(rect.height);
    const shooter = new Shell.Screenshot();
    const stream = Gio.MemoryOutputStream.new_resizable();
    if (!cursor) {
        await shooter.screenshot_area(x, y, w, h, stream);
    } else {
        const [content, scale, cursorContent, cursorPoint, cursorScale] =
            await shooter.screenshot_stage_to_content();
        const s = scale || 1;
        await Shell.Screenshot.composite_to_stream(content.get_texture(),
            Math.round(x * s), Math.round(y * s), Math.round(w * s), Math.round(h * s), s,
            cursorContent?.get_texture() ?? null,
            (cursorPoint?.x ?? 0) * s, (cursorPoint?.y ?? 0) * s, cursorScale || 1,
            stream);
    }
    stream.close(null);
    return stream.steal_as_bytes();
}

function callApp(method, params, timeout = OPEN_MARKUP_TIMEOUT_MS) {
    return new Promise((resolve, reject) => {
        Gio.DBus.session.call(BUS_NAME, OBJECT_PATH, INTERFACE, method, params, null,
            Gio.DBusCallFlags.NONE, timeout, null, (conn, res) => {
                try {
                    resolve(conn.call_finish(res));
                } catch (e) {
                    reject(e);
                }
            });
    });
}

/**
 * "Save to: Preview": writes the PNG to a temp file named like the capture would be and
 * opens it in Markup (macshot-app OpenMarkup). Returns the temp path.
 */
export async function openInPreview(capturer, settings, bytes, {date = new Date(), index = 1,
    sound = true} = {}) {
    if (sound)
        capturer.playShutter?.();
    const s = settings;
    const dir = joinPath(joinPath(GLib.get_user_runtime_dir(), 'macshot'),
        `preview-${Date.now()}-${Math.floor(Math.random() * 1e6)}`);
    GLib.mkdir_with_parents(dir, 0o700);
    const name = fileName({
        prefix: s?.name ?? 'Screenshot', includeDate: s?.includeDate ?? true, date, ext: 'png',
        index,
    });
    const path = joinPath(dir, name);
    const file = Gio.File.new_for_path(path);
    await new Promise((resolve, reject) => {
        file.replace_contents_bytes_async(toGBytes(bytes), null, false,
            Gio.FileCreateFlags.REPLACE_DESTINATION, null, (f, res) => {
                try {
                    f.replace_contents_finish(res);
                    resolve();
                } catch (e) {
                    reject(e);
                }
            });
    });
    await callApp('OpenMarkup', new GLib.Variant('(s)', [path]));
    return path;
}

/**
 * capture.js deliver() honouring the save-target setting: 'clipboard' → clipboard,
 * 'preview' → Markup on a temp file (falls back to a normal save if the app can't be
 * reached), 'file' → deliver() as is (location folder, thumbnail). An explicit
 * `{clipboard: true}` (the ⌃ shortcuts) always wins.
 *
 * @param {object} capturer - the real Capturer
 */
export async function deliverWithTarget(capturer, settings, bytes, opts = {}) {
    if (opts.clipboard)
        return capturer.deliver(bytes, opts);
    const target = readSaveTarget(settings);
    if (target === 'clipboard')
        return capturer.deliver(bytes, {...opts, clipboard: true});
    if (target === 'preview') {
        try {
            return await openInPreview(capturer, settings, bytes, opts);
        } catch (e) {
            console.warn(`macshot: Save to Preview failed (${e.message}); saving the file`);
            return capturer.deliver(bytes, {...opts, sound: false});
        }
    }
    return capturer.deliver(bytes, opts);
}

/**
 * A view of a Capturer (prototype-inherits everything else) whose captureArea,
 * captureScreens, captureWindow and deliver honour:
 *   - the capture timer (unless `timer: false`), with the countdown over the capture area;
 *   - save-target (file / clipboard / preview) — Capturer's own methods call this.deliver,
 *     which resolves to the view's deliver;
 *   - show-cursor for captureArea (Capturer draws it only for whole screens).
 * withClipboard(view, …) from capture.js composes with it. view.destroy() destroys the real
 * Capturer; view.unwrapped is the real Capturer.
 */
export function createCaptureView(capturer, settings, {timer = true} = {}) {
    const raw = capturer?.unwrapped ?? capturer;
    const proto = Object.getPrototypeOf(raw);
    const view = Object.create(raw);
    view.unwrapped = raw;
    const timed = (fn, rect) => (timer ? runWithTimer(settings, fn, {rect}) : fn());

    view.deliver = (bytes, opts = {}) => deliverWithTarget(raw, settings, bytes, opts);

    view.captureArea = (x, y, w, h, opts = {}) => timed(async () => {
        if (!readBool(settings, 'show-cursor'))
            return proto.captureArea.call(view, x, y, w, h, opts);
        const date = new Date();
        raw.commitPending?.();
        const rect = {x: Math.round(x), y: Math.round(y), width: Math.round(w),
            height: Math.round(h)};
        let monitor = opts.monitor;
        if (monitor === undefined || monitor === null || monitor < 0)
            monitor = monitorIndexAt(monitors(), rect.x + rect.width / 2, rect.y + rect.height / 2);
        const restore = raw.hideThumbnails?.() ?? (() => {});
        let bytes;
        try {
            bytes = await shootRect(rect, {cursor: true});
        } finally {
            restore();
        }
        return view.deliver(bytes, {...opts, monitor, date});
    }, {x, y, width: w, height: h});

    view.captureScreens = (opts = {}) => timed(() => {
        // Clipboard target: like the ⌃ variant, only the main display.
        const clipboard = opts.clipboard || readSaveTarget(settings) === 'clipboard';
        return proto.captureScreens.call(view, {...opts, clipboard});
    }, null);

    view.captureWindow = (win, opts = {}) => {
        let rect = null;
        try {
            const f = win.get_frame_rect();
            rect = {x: f.x, y: f.y, width: f.width, height: f.height};
        } catch {}
        return timed(() => proto.captureWindow.call(view, win, opts), rect);
    };

    view.destroy = () => raw.destroy();
    return view;
}

// ---------------------------------------------------------------------- folder chooser

function runSubprocess(argv, cancellable = null) {
    return new Promise((resolve, reject) => {
        let proc;
        try {
            const launcher = new Gio.SubprocessLauncher({
                flags: Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE,
            });
            proc = launcher.spawnv(argv);
        } catch (e) {
            reject(e);
            return;
        }
        // Cancelling (toolbar closed / extension disabled) also ends the child, so no dialog
        // is left behind.
        const cancelId = cancellable?.connect(() => proc.force_exit()) ?? 0;
        proc.communicate_utf8_async(null, null, (p, res) => {
            if (cancelId)
                cancellable.disconnect(cancelId);
            try {
                const [, stdout] = p.communicate_utf8_finish(res);
                resolve({status: p.get_if_exited() ? p.get_exit_status() : -1,
                    stdout: stdout ?? ''});
            } catch (e) {
                reject(e);
            }
        });
    });
}

export function portalPickFolder(current, cancellable = null) {
    return new Promise((resolve, reject) => {
        const bus = Gio.DBus.session;
        const token = `macshot${Date.now()}${Math.floor(Math.random() * 1e6)}`;
        const sender = bus.get_unique_name().slice(1).replace(/\./g, '_');
        const requestPath = `/org/freedesktop/portal/desktop/request/${sender}/${token}`;
        let subId = 0;
        let cancelId = 0;
        const finish = () => {
            if (subId)
                bus.signal_unsubscribe(subId);
            subId = 0;
            if (cancelId)
                cancellable.disconnect(cancelId);
            cancelId = 0;
        };
        subId = bus.signal_subscribe('org.freedesktop.portal.Desktop',
            'org.freedesktop.portal.Request', 'Response', requestPath, null,
            Gio.DBusSignalFlags.NONE,
            (_c, _s, _p, _i, _sig, params) => {
                finish();
                const [response, results] = params.deepUnpack();
                if (response !== 0) {
                    resolve(null);
                    return;
                }
                const uris = results.uris?.deepUnpack() ?? [];
                resolve(uris.length ? Gio.File.new_for_uri(uris[0]).get_path() : null);
            });
        const options = {
            handle_token: new GLib.Variant('s', token),
            directory: new GLib.Variant('b', true),
            modal: new GLib.Variant('b', true),
        };
        if (current) {
            const enc = new TextEncoder().encode(`${current}\0`);
            options.current_folder = new GLib.Variant('ay', enc);
        }
        bus.call('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop',
            'org.freedesktop.portal.FileChooser', 'OpenFile',
            new GLib.Variant('(ssa{sv})', ['', PICK_FOLDER_TITLE, options]), null,
            Gio.DBusCallFlags.NONE, -1, null, (c, res) => {
                try {
                    c.call_finish(res);
                } catch (e) {
                    finish();
                    reject(e);
                }
            });
        if (cancellable) {
            // GCancellable.connect runs the handler at once when already cancelled.
            cancelId = cancellable.connect(() => {
                bus.call('org.freedesktop.portal.Desktop', requestPath,
                    'org.freedesktop.portal.Request', 'Close', null, null,
                    Gio.DBusCallFlags.NONE, -1, null, null);
                GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                    finish();
                    resolve(null);
                    return GLib.SOURCE_REMOVE;
                });
            });
        }
    });
}

/**
 * Asks for a folder: zenity when installed (the shell can't show Gtk dialogs itself), else
 * the xdg-desktop-portal FileChooser. Resolves to a path, or null when cancelled.
 */
export async function pickFolder(current, cancellable = null) {
    const zenity = GLib.find_program_in_path('zenity');
    if (zenity) {
        const argv = [zenity, '--file-selection', '--directory', `--title=${PICK_FOLDER_TITLE}`];
        if (current)
            argv.push(`--filename=${current.replace(/\/?$/, '/')}`);
        const {status, stdout} = await runSubprocess(argv, cancellable);
        const path = stdout.trim();
        return status === 0 && path && !cancellable?.is_cancelled() ? path : null;
    }
    return portalPickFolder(current, cancellable);
}

// ---------------------------------------------------------------------- microphones

async function listMicrophones() {
    if (GLib.find_program_in_path('pactl')) {
        try {
            const {status, stdout} = await runSubprocess(['pactl', '-f', 'json', 'list', 'sources']);
            if (status === 0)
                return parseSources(stdout);
        } catch {}
    }
    try {
        const Volume = await import('resource:///org/gnome/shell/ui/status/volume.js');
        const ctl = Volume.getMixerControl();
        return ctl.get_sources()
            .filter(s => s && !String(s.get_name()).endsWith('.monitor'))
            .map(s => ({name: s.get_name(), description: s.get_description() || s.get_name()}));
    } catch {
        return [];
    }
}

// ---------------------------------------------------------------------- the toolbar

/**
 * The ⌘⇧5 toolbar. open() shows it on the display under the pointer; it closes itself after
 * a capture/recording starts, on ✕/Esc, or when monitors change. onClosed runs each time it
 * fully closes.
 */
export class Toolbar {
    /**
     * @param {object} params
     * @param {object} params.extension - the Extension (recorder lookup: extension.recorder)
     * @param {object} params.settings - MacshotSettings (or Gio.Settings)
     * @param {object} params.capturer - capture.js Capturer (or a createCaptureView view)
     * @param {object} [params.recorder] - recorder.js Recorder; default extension.recorder,
     *   else one created on first use
     * @param {() => void} [params.onClosed]
     * @param {(current: string, cancellable: Gio.Cancellable) => Promise<string|null>}
     *   [params.folderPicker] - for
     *   "Other Location…"; default pickFolder (zenity, else the portal)
     */
    constructor({extension, settings, capturer, recorder = null, onClosed = null,
        folderPicker = pickFolder}) {
        this._folderPicker = folderPicker;
        this._extension = extension;
        this._settings = settings;
        this._gs = gsettingsOf(settings);
        this._raw = capturer?.unwrapped ?? capturer;
        this._view = createCaptureView(this._raw, settings, {timer: false});
        this._recorder = recorder;
        this._ownsRecorder = false;
        this._onClosed = onClosed;
        this._overlay = null;
        this._grab = null;
        this._session = null; // {mode, sel} while the toolbar (or a child dialog) is up
        this._picker = null;
        this._choosing = false;
        this._stylesheet = null;
        this._sources = [];
        this._monitorsChangedId = 0;
        this._tooltipId = 0;
        this._destroyed = false;
    }

    /** True while the bar, the window picker it opened, or its folder dialog is up. */
    get active() {
        return !!(this._overlay || this._picker || this._choosing);
    }

    get isOpen() {
        return !!this._overlay;
    }

    get mode() {
        return this._session?.mode ?? normalizeMode(this._gs.get_string('toolbar-mode'));
    }

    /** Current selection {monitorIndex, rect} (for tests and callers), or null. */
    get selection() {
        return this._session ? {...this._session.sel, rect: {...this._session.sel.rect}} : null;
    }

    /**
     * Shows the toolbar. While a recording runs, stops it instead (⌘⇧5 again = stop).
     *
     * @returns {boolean} whether the toolbar is showing
     */
    open() {
        if (this._destroyed)
            return false;
        if (this._overlay)
            return true;
        const rec = this._recorder ?? this._extension?.recorder;
        if (rec?.isRecording) {
            rec.stop().catch?.(e => logError(e, 'macshot: stop recording'));
            return false;
        }
        cancelTimer();
        this._raw?.commitPending?.();

        if (!this._session) {
            const mons = monitors();
            if (!mons.length)
                return false;
            let saved = [];
            try {
                saved = this._gs.get_value('last-selection').deepUnpack();
            } catch {}
            this._session = {
                mode: normalizeMode(this._gs.get_string('toolbar-mode')),
                sel: initialSelection({
                    saved, remember: this._gs.get_boolean('remember-selection'),
                    monitors: mons, pointerMonitor: pointerMonitorIndex(),
                }),
            };
            this._loadStylesheet();
            this._loadSources();
        }
        if (!this._monitorsChangedId) {
            this._monitorsChangedId = Main.layoutManager.connect('monitors-changed',
                () => this.close());
        }
        if (!this._buildOverlay()) {
            this.close();
            return false;
        }
        return true;
    }

    /** Closes everything (bar, picker, menu); a running countdown/capture continues. */
    close() {
        const wasActive = !!this._session;
        this._teardownOverlay();
        if (this._picker) {
            const picker = this._picker;
            this._picker = null;
            try {
                picker.close();
            } catch (e) {
                logError(e, 'macshot: closing window picker');
            }
        }
        if (this._monitorsChangedId) {
            Main.layoutManager.disconnect(this._monitorsChangedId);
            this._monitorsChangedId = 0;
        }
        this._session = null;
        this._choosing = false;
        this._chooseCancellable?.cancel();
        this._chooseCancellable = null;
        this._unloadStylesheet();
        if (wasActive)
            this._onClosed?.();
    }

    destroy() {
        if (this._destroyed)
            return;
        this.close();
        this._destroyed = true;
        cancelTimer();
        if (this._ownsRecorder) {
            try {
                this._recorder?.destroy();
            } catch (e) {
                logError(e, 'macshot: recorder destroy');
            }
        }
        this._recorder = null;
        this._raw = null;
        this._view = null;
    }

    // -------------------------------------------------------------- stylesheet

    _loadStylesheet() {
        if (this._stylesheet)
            return;
        try {
            const theme = St.ThemeContext.get_for_stage(global.stage).get_theme();
            const file = Gio.File.new_for_path(STYLESHEET);
            theme.load_stylesheet(file);
            this._stylesheet = {theme, file};
        } catch (e) {
            logError(e, 'macshot: toolbar stylesheet');
        }
    }

    _unloadStylesheet() {
        if (!this._stylesheet)
            return;
        try {
            this._stylesheet.theme.unload_stylesheet(this._stylesheet.file);
        } catch {}
        this._stylesheet = null;
    }

    _loadSources() {
        listMicrophones().then(list => {
            this._sources = list;
            if (this._menu?.visible && isRecordMode(this._session?.mode))
                this._rebuildMenu();
        }).catch(() => {});
    }

    // -------------------------------------------------------------- building

    _buildOverlay() {
        const stageW = global.stage.width, stageH = global.stage.height;
        const overlay = new St.Widget({
            name: 'macshotToolbarOverlay',
            reactive: true,
            can_focus: true,
            x: 0, y: 0, width: stageW, height: stageH,
        });
        this._overlay = overlay;

        this._dims = [0, 1, 2, 3].map(() => {
            const d = new St.Widget({style_class: 'macshot-toolbar-dim', visible: false});
            overlay.add_child(d);
            return d;
        });
        this._hint = new St.Widget({style_class: 'macshot-toolbar-screen-hint', visible: false});
        overlay.add_child(this._hint);

        this._frame = new St.DrawingArea({visible: false});
        this._frame.connect('repaint', area => this._paintFrame(area));
        overlay.add_child(this._frame);
        this._handles = {};
        for (const h of ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w']) {
            const w = new St.Widget({style_class: 'macshot-toolbar-handle', visible: false});
            overlay.add_child(w);
            this._handles[h] = w;
        }
        this._sizeLabel = new St.Label({style_class: 'macshot-toolbar-size', visible: false});
        overlay.add_child(this._sizeLabel);

        this._camera = new St.Icon({
            icon_name: 'camera-photo-symbolic',
            icon_size: Math.round(Meta.prefs_get_cursor_size() * 1.25),
            style: 'color: #f2f2f2; icon-shadow: 0 1px 3px rgba(0, 0, 0, 0.9);',
            visible: false,
        });
        overlay.add_child(this._camera);

        this._bar = this._buildBar();
        overlay.add_child(this._bar);

        this._menu = new St.BoxLayout({
            style_class: 'macshot-toolbar-menu',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: true,
            visible: false,
            name: 'macshotToolbarMenu',
        });
        overlay.add_child(this._menu);

        this._tooltip = new St.Label({style_class: 'macshot-toolbar-tooltip', visible: false});
        overlay.add_child(this._tooltip);

        overlay.connect('button-press-event', (_a, e) => this._onPress(e));
        overlay.connect('button-release-event', (_a, e) => this._onRelease(e));
        overlay.connect('motion-event', (_a, e) => this._onMotion(e));
        overlay.connect('key-press-event', (_a, e) => this._onKeyPress(e));
        overlay.connect('scroll-event', () => Clutter.EVENT_STOP);
        overlay.connect('touch-event', () => Clutter.EVENT_STOP);

        Main.uiGroup.add_child(overlay);
        Main.uiGroup.set_child_above_sibling(overlay, null);

        try {
            this._grab = Main.pushModal(overlay, {actionMode: Shell.ActionMode.POPUP});
        } catch (e) {
            logError(e, 'macshot: toolbar grab');
            this._grab = null;
        }
        if (!this._grab) {
            this._teardownOverlay();
            return false;
        }
        overlay.grab_key_focus();

        this._placeBar();
        this._applyMode();
        const [px, py] = global.get_pointer();
        this._hover(px, py);
        return true;
    }

    _teardownOverlay() {
        this._cancelTooltip();
        this._drag = null;
        this._barDrag = null;
        if (this._grab) {
            const grab = this._grab;
            this._grab = null;
            try {
                Main.popModal(grab);
            } catch (e) {
                logError(e, 'macshot: toolbar popModal');
            }
        }
        if (this._overlay) {
            this._overlay.destroy();
            this._overlay = null;
        }
        this._bar = this._menu = this._tooltip = this._frame = this._sizeLabel = null;
        this._camera = this._hint = this._dims = this._handles = null;
        this._modeButtons = null;
        this._actionButton = this._optionsButton = null;
    }

    _button({styleClass = 'macshot-toolbar-button', child, label, onClick}) {
        const button = new St.Button({
            style_class: styleClass,
            child,
            can_focus: true,
            reactive: true,
            accessible_name: label,
        });
        button.connect('clicked', () => {
            this._cancelTooltip();
            onClick();
        });
        if (label && styleClass.includes('macshot-toolbar-button'))
            button.connect('notify::hover', () => this._onButtonHover(button, label));
        return button;
    }

    _separator() {
        return new St.Widget({style_class: 'macshot-toolbar-separator', y_expand: true});
    }

    _modeChild(info) {
        const icon = new St.Icon({icon_name: info.icon});
        if (!info.record)
            return icon;
        const box = new St.Widget({layout_manager: new Clutter.BinLayout()});
        box.add_child(icon);
        box.add_child(new St.Widget({
            style_class: 'macshot-toolbar-record-dot',
            x_align: Clutter.ActorAlign.END,
            y_align: Clutter.ActorAlign.END,
            x_expand: true, y_expand: true,
        }));
        return box;
    }

    _buildBar() {
        const bar = new St.BoxLayout({
            name: 'macshotToolbar',
            style_class: 'macshot-toolbar',
            reactive: true,
        });
        // No button-press-event handler here: in GNOME 50 an ancestor stopping the press
        // cancels St.Button's click gesture. Bar dragging is started by the overlay.

        bar.add_child(this._button({
            styleClass: 'macshot-toolbar-button macshot-toolbar-close',
            child: new St.Icon({icon_name: 'window-close-symbolic'}),
            label: 'Close',
            onClick: () => this.close(),
        }));
        bar.add_child(this._separator());

        this._modeButtons = {};
        for (const mode of MODES) {
            if (mode === 'record-screen')
                bar.add_child(this._separator());
            const info = MODE_INFO[mode];
            const b = this._button({
                child: this._modeChild(info),
                label: info.label,
                onClick: () => this._setMode(mode),
            });
            b.name = `macshotMode-${mode}`;
            this._modeButtons[mode] = b;
            bar.add_child(b);
        }
        bar.add_child(this._separator());

        const optBox = new St.BoxLayout({style_class: 'macshot-toolbar-options'});
        optBox.add_child(new St.Label({text: 'Options', y_align: Clutter.ActorAlign.CENTER}));
        optBox.add_child(new St.Icon({icon_name: 'pan-down-symbolic',
            y_align: Clutter.ActorAlign.CENTER}));
        this._optionsButton = this._button({
            styleClass: 'macshot-toolbar-button macshot-toolbar-options-button',
            child: optBox,
            label: null,
            onClick: () => this._toggleMenu(),
        });
        this._optionsButton.name = 'macshotOptions';
        bar.add_child(this._optionsButton);

        this._actionButton = this._button({
            styleClass: 'macshot-toolbar-action',
            child: new St.Label({text: 'Capture'}),
            label: 'Capture',
            onClick: () => this._perform(),
        });
        this._actionButton.name = 'macshotAction';
        bar.add_child(this._actionButton);
        return bar;
    }

    _barSize() {
        const [, w] = this._bar.get_preferred_width(-1);
        const [, h] = this._bar.get_preferred_height(w);
        return [Math.round(w), Math.round(h)];
    }

    _placeBar() {
        const idx = pointerMonitorIndex();
        const mon = monitors()[idx];
        const [w, h] = this._barSize();
        let saved = [];
        try {
            saved = this._gs.get_value('toolbar-position').deepUnpack();
        } catch {}
        const pos = toolbarPlacement({monitor: mon, monitorIndex: idx, width: w, height: h, saved});
        this._bar.set_position(pos.x, pos.y);
    }

    _barRect() {
        if (!this._bar)
            return null;
        const [w, h] = this._barSize();
        return {x: this._bar.x, y: this._bar.y, width: w, height: h};
    }

    _menuRect() {
        if (!this._menu?.visible)
            return null;
        return {x: this._menu.x, y: this._menu.y, width: this._menu.width, height: this._menu.height};
    }

    _overChrome(x, y) {
        return pointInRect(x, y, this._barRect()) || pointInRect(x, y, this._menuRect());
    }

    // -------------------------------------------------------------- mode & visuals

    _setMode(mode) {
        if (!this._session)
            return;
        this._closeMenu();
        this._session.mode = normalizeMode(mode);
        try {
            this._gs.set_string('toolbar-mode', this._session.mode);
        } catch (e) {
            logError(e, 'macshot: toolbar-mode');
        }
        this._applyMode();
        const [px, py] = global.get_pointer();
        this._hover(px, py);
        if (this._session.mode === 'capture-window')
            this._startWindowPicker();
    }

    _applyMode() {
        const mode = this._session.mode;
        for (const [m, b] of Object.entries(this._modeButtons)) {
            if (m === mode)
                b.add_style_pseudo_class('checked');
            else
                b.remove_style_pseudo_class('checked');
        }
        const text = actionLabel(mode);
        this._actionButton.child.text = text;
        this._actionButton.accessible_name = text;
        this._camera.icon_name = isRecordMode(mode) ? 'camera-video-symbolic' : 'camera-photo-symbolic';
        this._updateSelectionVisuals();
    }

    _updateSelectionVisuals() {
        if (!this._overlay)
            return;
        const show = needsSelection(this._session.mode);
        const rect = this._session.sel.rect;
        const stage = {x: 0, y: 0, width: global.stage.width, height: global.stage.height};
        const dims = dimRects(stage, rect);
        for (let i = 0; i < 4; i++) {
            const d = dims[i];
            this._dims[i].set_position(d.x, d.y);
            this._dims[i].set_size(d.width, d.height);
            this._dims[i].visible = show && d.width > 0 && d.height > 0;
        }
        this._frame.visible = show;
        this._sizeLabel.visible = show;
        for (const w of Object.values(this._handles))
            w.visible = show;
        if (!show)
            return;
        this._frame.set_position(rect.x - 1, rect.y - 1);
        this._frame.set_size(rect.width + 2, rect.height + 2);
        this._frame.queue_repaint();
        const centers = handleCenters(rect);
        for (const [h, w] of Object.entries(this._handles)) {
            const [, hw] = w.get_preferred_width(-1);
            const [, hh] = w.get_preferred_height(hw);
            w.set_position(Math.round(centers[h].x - hw / 2), Math.round(centers[h].y - hh / 2));
        }
        this._sizeLabel.text = sizeText(rect);
        const [, lw] = this._sizeLabel.get_preferred_width(-1);
        const [, lh] = this._sizeLabel.get_preferred_height(lw);
        const mon = monitors()[this._session.sel.monitorIndex] ?? stage;
        const p = sizeLabelPosition(rect, lw, lh, mon);
        this._sizeLabel.set_position(p.x, p.y);
    }

    _paintFrame(area) {
        const cr = area.get_context();
        const [w, h] = area.get_surface_size();
        cr.setLineWidth(1);
        cr.setSourceRGBA(0, 0, 0, 0.55);
        cr.rectangle(0.5, 0.5, w - 1, h - 1);
        cr.stroke();
        cr.setSourceRGBA(1, 1, 1, 0.95);
        cr.setDash([5, 4], 0);
        cr.rectangle(0.5, 0.5, w - 1, h - 1);
        cr.stroke();
        cr.$dispose();
    }

    _setCursor(name) {
        this._overlay?.set_cursor_type(Clutter.CursorType[name] ?? Clutter.CursorType.DEFAULT);
    }

    /** Pointer feedback while nothing is being dragged. */
    _hover(x, y) {
        if (!this._overlay)
            return;
        const mode = this._session.mode;
        const chrome = this._overChrome(x, y);
        if (isScreenMode(mode) && !chrome) {
            const idx = monitorIndexAt(monitors(), x, y);
            const m = monitors()[idx];
            if (m) {
                this._hint.set_position(m.x, m.y);
                this._hint.set_size(m.width, m.height);
                this._hint.show();
            }
            const size = this._camera.icon_size;
            this._camera.set_position(Math.round(x - size / 2), Math.round(y - size / 2));
            this._camera.show();
            this._setCursor('NONE');
            return;
        }
        this._hint.hide();
        this._camera.hide();
        if (chrome || !needsSelection(mode)) {
            this._setCursor('DEFAULT');
            return;
        }
        this._setCursor(cursorForHit(hitTest(this._session.sel.rect, x, y, HANDLE_GRAB)));
    }

    // -------------------------------------------------------------- tooltip

    _onButtonHover(button, label) {
        this._cancelTooltip();
        if (!button.hover || this._menu?.visible)
            return;
        this._tooltipId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, TOOLTIP_DELAY_MS, () => {
            this._tooltipId = 0;
            if (!this._tooltip || !button.hover)
                return GLib.SOURCE_REMOVE;
            this._tooltip.text = label;
            const [, tw] = this._tooltip.get_preferred_width(-1);
            const [, th] = this._tooltip.get_preferred_height(tw);
            const [bx, by] = button.get_transformed_position();
            const [bw] = button.get_transformed_size();
            let y = by - th - 10;
            if (y < 0)
                y = by + button.height + 10;
            const pos = clampBox(bx + (bw - tw) / 2, y, tw, th,
                {x: 0, y: 0, width: global.stage.width, height: global.stage.height});
            this._tooltip.set_position(pos.x, pos.y);
            this._tooltip.show();
            return GLib.SOURCE_REMOVE;
        });
    }

    _cancelTooltip() {
        if (this._tooltipId) {
            GLib.source_remove(this._tooltipId);
            this._tooltipId = 0;
        }
        this._tooltip?.hide();
    }

    // -------------------------------------------------------------- options menu

    _toggleMenu() {
        if (this._menu.visible)
            this._closeMenu();
        else
            this._rebuildMenu();
    }

    _closeMenu() {
        if (this._menu)
            this._menu.hide();
    }

    _header(text) {
        return new St.Label({text, style_class: 'macshot-toolbar-menu-header'});
    }

    _menuItem(label, checked, onActivate) {
        const box = new St.BoxLayout({style_class: 'macshot-toolbar-menu-item-box',
            x_align: Clutter.ActorAlign.START, x_expand: true});
        box.add_child(new St.Icon({icon_name: 'object-select-symbolic',
            opacity: checked ? 255 : 0}));
        box.add_child(new St.Label({text: label, y_align: Clutter.ActorAlign.CENTER}));
        const item = new St.Button({
            style_class: 'macshot-toolbar-menu-item',
            child: box,
            x_align: Clutter.ActorAlign.FILL,
            x_expand: true,
            accessible_name: label,
        });
        item.connect('clicked', () => {
            this._closeMenu();
            onActivate();
        });
        return item;
    }

    _menuSeparator() {
        return new St.Widget({style_class: 'macshot-toolbar-menu-separator'});
    }

    /** The menu's sections as plain data (also used by tests). */
    menuModel() {
        const gs = this._gs;
        const mode = this._session?.mode ?? this.mode;
        const home = GLib.get_home_dir();
        const sections = [];
        sections.push({title: 'Save to', items: saveToItems({
            saveTarget: readSaveTarget(this._settings),
            location: gs.get_string('location'),
            recent: gs.get_strv('recent-locations'),
            home,
        }).map(i => ({...i, kind: 'save'}))});
        const t = timerChoice(gs.get_int('timer'));
        sections.push({title: 'Timer', items: [
            {id: 0, label: 'None'}, {id: 5, label: '5 Seconds'}, {id: 10, label: '10 Seconds'},
        ].map(i => ({...i, kind: 'timer', checked: i.id === t}))});
        if (isRecordMode(mode)) {
            sections.push({title: 'Microphone', items:
                microphoneItems(gs.get_string('microphone'), this._sources)
                    .map(i => ({...i, kind: 'mic'}))});
        }
        sections.push({title: 'Options', items: TOGGLES
            .filter(o => !o.recordOnly || isRecordMode(mode))
            .map(o => ({id: o.key, label: o.label, kind: 'toggle', checked: gs.get_boolean(o.key)}))});
        return sections;
    }

    /** Applies a menu item from menuModel() (what clicking it does). */
    activateMenuItem(item) {
        const gs = this._gs;
        const home = GLib.get_home_dir();
        switch (item.kind) {
        case 'save': {
            if (item.id === 'other') {
                this._chooseOtherLocation();
                return;
            }
            const change = applySaveTo(item, home);
            if (!change)
                return;
            if (change.location !== undefined)
                gs.set_string('location', change.location);
            gs.set_string('save-target', change.saveTarget);
            return;
        }
        case 'timer':
            gs.set_int('timer', item.id);
            return;
        case 'mic':
            gs.set_string('microphone', item.id);
            return;
        case 'toggle':
            gs.set_boolean(item.id, !gs.get_boolean(item.id));
        }
    }

    _rebuildMenu() {
        const menu = this._menu;
        if (!menu)
            return;
        this._cancelTooltip();
        menu.destroy_all_children();
        let first = true;
        for (const section of this.menuModel()) {
            if (!first)
                menu.add_child(this._menuSeparator());
            first = false;
            menu.add_child(this._header(section.title));
            for (const item of section.items) {
                const it = this._menuItem(item.label, item.checked, () => {
                    try {
                        this.activateMenuItem(item);
                    } catch (e) {
                        logError(e, 'macshot: toolbar option');
                    }
                });
                it.name = `macshotMenu-${item.kind}-${item.id}`;
                menu.add_child(it);
            }
        }
        menu.show();
        const [, w] = menu.get_preferred_width(-1);
        const [, h] = menu.get_preferred_height(w);
        const [ox, oy] = this._optionsButton.get_transformed_position();
        const [ow, oh] = this._optionsButton.get_transformed_size();
        const barRect = this._barRect();
        const idx = monitorIndexAt(monitors(), barRect.x + barRect.width / 2,
            barRect.y + barRect.height / 2);
        const bounds = monitors()[idx] ?? {x: 0, y: 0, width: global.stage.width,
            height: global.stage.height};
        const pos = menuPlacement({x: ox, y: barRect.y, width: ow, height: barRect.height || oh},
            Math.round(w), Math.round(h), bounds);
        menu.set_position(pos.x, pos.y);
    }

    // -------------------------------------------------------------- events

    _startBarDrag(x, y) {
        this._closeMenu();
        this._barDrag = {sx: x, sy: y, bx: this._bar.x, by: this._bar.y};
        this._setCursor('MOVE');
    }

    _onPress(event) {
        if (event.get_button() !== Clutter.BUTTON_PRIMARY)
            return Clutter.EVENT_STOP;
        const [x, y] = event.get_coords();
        // Only a press that starts on a display (not on the bar/menu) can capture it on release.
        this._pressMonitor = null;
        // Presses on the bar's and menu's buttons must propagate (see _buildBar).
        if (pointInRect(x, y, this._menuRect()))
            return Clutter.EVENT_PROPAGATE;
        if (pointInRect(x, y, this._barRect())) {
            const target = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y);
            if (target === this._bar)
                this._startBarDrag(x, y);
            return Clutter.EVENT_PROPAGATE;
        }
        if (this._menu.visible) {
            // A click outside the open menu only closes it.
            this._closeMenu();
            return Clutter.EVENT_STOP;
        }
        const mode = this._session.mode;
        if (needsSelection(mode)) {
            const sel = this._session.sel;
            const hit = hitTest(sel.rect, x, y, HANDLE_GRAB);
            if (hit) {
                this._drag = {kind: hit, sx: x, sy: y, start: {...sel.rect},
                    bounds: monitorRect(monitors()[sel.monitorIndex])};
            } else {
                const idx = monitorIndexAt(monitors(), x, y);
                this._drag = {kind: 'new', sx: x, sy: y, start: {...sel.rect},
                    startMonitor: sel.monitorIndex, monitorIndex: idx,
                    bounds: monitorRect(monitors()[idx])};
            }
            this._setCursor(cursorForHit(hit === null ? null : hit));
        } else if (isScreenMode(mode)) {
            this._pressMonitor = monitorIndexAt(monitors(), x, y);
        }
        return Clutter.EVENT_STOP;
    }

    _onMotion(event) {
        const [x, y] = event.get_coords();
        if (this._barDrag) {
            const d = this._barDrag;
            const [w, h] = this._barSize();
            const idx = monitorIndexAt(monitors(), x, y);
            const pos = clampBox(d.bx + x - d.sx, d.by + y - d.sy, w, h, monitors()[idx]);
            this._bar.set_position(pos.x, pos.y);
            return Clutter.EVENT_STOP;
        }
        if (this._drag) {
            const d = this._drag;
            const sel = this._session.sel;
            const dx = x - d.sx, dy = y - d.sy;
            if (d.kind === 'move') {
                sel.rect = moveRect(d.start, dx, dy, d.bounds);
            } else if (d.kind === 'new') {
                const r = rectBetween(d.sx, d.sy, x, y, d.bounds);
                if (r.width >= NEW_SELECTION_MIN || r.height >= NEW_SELECTION_MIN || d.started) {
                    d.started = true;
                    sel.monitorIndex = d.monitorIndex;
                    sel.rect = r.width && r.height ? r : {...r, width: Math.max(1, r.width),
                        height: Math.max(1, r.height)};
                }
            } else {
                sel.rect = resizeRect(d.start, d.kind, dx, dy, d.bounds);
            }
            this._updateSelectionVisuals();
            return Clutter.EVENT_STOP;
        }
        this._hover(x, y);
        return Clutter.EVENT_STOP;
    }

    _onRelease(event) {
        if (event.get_button() !== Clutter.BUTTON_PRIMARY)
            return Clutter.EVENT_STOP;
        const [x, y] = event.get_coords();
        const pressed = this._pressMonitor;
        this._pressMonitor = null;
        if (!this._barDrag && !this._drag && this._overChrome(x, y))
            return Clutter.EVENT_PROPAGATE;
        if (this._barDrag) {
            this._barDrag = null;
            const r = this._barRect();
            const idx = monitorIndexAt(monitors(), r.x + r.width / 2, r.y + r.height / 2);
            try {
                this._gs.set_value('toolbar-position', new GLib.Variant('ai',
                    encodeToolbarPosition(idx, r.x, r.y, monitors()[idx])));
            } catch (e) {
                logError(e, 'macshot: toolbar-position');
            }
            this._hover(x, y);
            return Clutter.EVENT_STOP;
        }
        if (this._drag) {
            const d = this._drag;
            this._drag = null;
            if (d.kind === 'new' && !d.started) {
                // A plain click outside the selection changes nothing.
                this._session.sel.rect = d.start;
                this._session.sel.monitorIndex = d.startMonitor;
            }
            this._updateSelectionVisuals();
            this._hover(x, y);
            return Clutter.EVENT_STOP;
        }
        if (isScreenMode(this._session.mode) && pressed !== undefined && pressed !== null) {
            const idx = monitorIndexAt(monitors(), x, y);
            if (idx === pressed && idx >= 0)
                this._perform({monitorIndex: idx});
        }
        return Clutter.EVENT_STOP;
    }

    _onKeyPress(event) {
        const sym = event.get_key_symbol();
        if (sym === Clutter.KEY_Escape) {
            if (this._menu?.visible)
                this._closeMenu();
            else
                this.close();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter ||
            sym === Clutter.KEY_ISO_Enter) {
            if (!this._drag && !this._barDrag)
                this._perform();
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_STOP;
    }

    // -------------------------------------------------------------- actions

    _rememberSelection() {
        const {monitorIndex, rect} = this._session.sel;
        const mon = monitors()[monitorIndex];
        if (!mon)
            return;
        try {
            this._gs.set_value('last-selection',
                new GLib.Variant('ai', encodeSelection(monitorIndex, rect, mon)));
        } catch (e) {
            logError(e, 'macshot: last-selection');
        }
    }

    /** The display the bar is on (record-screen via Enter / the Record button). */
    _barMonitorIndex() {
        const r = this._barRect();
        if (!r)
            return pointerMonitorIndex();
        return Math.max(0, monitorIndexAt(monitors(), r.x + r.width / 2, r.y + r.height / 2));
    }

    /**
     * Does what the Capture/Record button does (also Enter, or a click on a display in the
     * entire-screen modes with `monitorIndex`). Resolves when the capture is delivered or the
     * recording started.
     */
    perform(opts) {
        return this._perform(opts);
    }

    async _perform({monitorIndex} = {}) {
        if (!this._session || !this._overlay)
            return null;
        const mode = this._session.mode;
        if (mode === 'capture-window') {
            this._startWindowPicker();
            return null;
        }
        const sel = this._session.sel;
        const mons = monitors();
        let rect = null;
        let job;
        const view = this._view;
        switch (mode) {
        case 'capture-selection': {
            rect = {...sel.rect};
            const mi = sel.monitorIndex;
            job = () => view.captureArea(rect.x, rect.y, rect.width, rect.height, {monitor: mi});
            break;
        }
        case 'capture-screen':
            if (monitorIndex !== undefined && mons[monitorIndex]) {
                rect = monitorRect(mons[monitorIndex]);
                job = () => view.captureArea(rect.x, rect.y, rect.width, rect.height,
                    {monitor: monitorIndex});
            } else {
                // The Capture button / Enter: every display, as ⌘⇧3.
                rect = monitorRect(mons[this._barMonitorIndex()]);
                job = () => view.captureScreens({});
            }
            break;
        case 'record-screen': {
            const mi = monitorIndex ?? this._barMonitorIndex();
            rect = monitorRect(mons[mi]);
            job = async () => (await this._getRecorder()).start({monitor: mi});
            break;
        }
        case 'record-selection': {
            rect = {...sel.rect};
            const mi = sel.monitorIndex;
            job = async () => (await this._getRecorder()).start({rect: toRecorderRect(rect),
                monitor: mi});
            break;
        }
        }
        if (needsSelection(mode))
            this._rememberSelection();
        const settings = this._settings;
        this.close();
        try {
            await waitForFrame(rect);
            return await runWithTimer(settings, job, {rect});
        } catch (e) {
            logError(e, `macshot: toolbar ${mode}`);
            if (isRecordMode(mode))
                Main.notify('macshot', `Recording failed: ${e.message}`);
            return null;
        }
    }

    async _getRecorder() {
        if (this._recorder)
            return this._recorder;
        if (this._extension?.recorder)
            return this._extension.recorder;
        const {Recorder} = await import('./recorder.js');
        if (this._destroyed)
            throw new Error('toolbar destroyed');
        this._recorder = new Recorder({extension: this._extension, settings: this._settings});
        this._ownsRecorder = true;
        return this._recorder;
    }

    /** Hides the bar for a child UI (window picker, folder dialog), keeping the session. */
    _suspend() {
        this._teardownOverlay();
    }

    _resume() {
        if (this._destroyed || !this._session || this._overlay)
            return;
        if (!this._buildOverlay())
            this.close();
    }

    async _startWindowPicker() {
        if (this._picker || !this._session)
            return;
        const [px, py] = global.get_pointer();
        const monitorIndex = monitorIndexAt(monitors(), px, py);
        this._suspend();
        // A placeholder so active stays true while the module loads.
        this._picker = {close() {}};
        let WindowPicker;
        try {
            ({WindowPicker} = await import('./windowPicker.js'));
        } catch (e) {
            logError(e, 'macshot: windowPicker.js unavailable');
        }
        if (!this._session) {
            this._picker = null;
            return;
        }
        if (typeof WindowPicker !== 'function') {
            this._picker = null;
            this._session.mode = 'capture-selection';
            this._resume();
            return;
        }
        const settings = this._settings;
        const view = this._view;
        let captured = false;
        // The picker captures through this: timer + save-target.
        const capture = Object.create(view);
        capture.clipboard = false;
        capture.captureWindow = (win, opts = {}) => {
            captured = true;
            let rect = null;
            try {
                const f = win.get_frame_rect();
                rect = {x: f.x, y: f.y, width: f.width, height: f.height};
            } catch {}
            return runWithTimer(settings, () => view.captureWindow(win, opts), {rect});
        };
        capture.captureArea = (x, y, w, h, opts = {}) => {
            captured = true;
            return runWithTimer(settings, () => view.captureArea(x, y, w, h, opts),
                {rect: {x, y, width: w, height: h}});
        };
        capture.deliver = (bytes, opts = {}) => {
            captured = true;
            return view.deliver(bytes, opts);
        };
        const picker = new WindowPicker({
            settings,
            capture,
            clipboard: false,
            onDone: result => {
                if (this._picker !== picker)
                    return;
                this._picker = null;
                if (result === 'selection' && !captured && this._session) {
                    // Space in window mode: back to the toolbar, selection mode.
                    this._session.mode = 'capture-selection';
                    try {
                        this._gs.set_string('toolbar-mode', 'capture-selection');
                    } catch {}
                    GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                        this._resume();
                        return GLib.SOURCE_REMOVE;
                    });
                } else {
                    this.close();
                }
            },
        });
        this._picker = picker;
        try {
            picker.open(monitorIndex);
        } catch (e) {
            logError(e, 'macshot: opening window picker');
            this._picker = null;
            this._resume();
        }
    }

    async _chooseOtherLocation() {
        if (!this._session || this._choosing)
            return;
        const gs = this._gs;
        const home = GLib.get_home_dir();
        const current = expandHome(gs.get_string('location'), home);
        this._choosing = true;
        const cancellable = new Gio.Cancellable();
        this._chooseCancellable = cancellable;
        this._suspend();
        let path = null;
        try {
            path = await this._folderPicker(current, cancellable);
        } catch (e) {
            logError(e, 'macshot: folder chooser');
        }
        if (cancellable.is_cancelled() || !this._choosing || this._destroyed)
            return; // closed meanwhile
        this._choosing = false;
        this._chooseCancellable = null;
        if (path) {
            gs.set_string('location', collapseHome(path, home));
            gs.set_string('save-target', 'file');
            gs.set_strv('recent-locations', addRecent(gs.get_strv('recent-locations'), path));
        }
        this._resume();
    }
}

