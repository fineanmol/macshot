// Capturing and delivering screenshots: Shell.Screenshot wrappers, shutter
// sound, clipboard, temp files and the io.github.fineanmol.Macshot D-Bus client.
//
// Contract (CONTRACTS.md "capture.js"):
//   new Capturer(extension)
//   captureArea(x, y, w, h, {clipboard, monitor})   logical stage coords
//   captureMonitor(monitorIndex) -> Uint8Array PNG
//   captureScreens({clipboard})                     ⌘⇧3, one file per monitor
//   captureWindow(metaWindow, {clipboard, shadow, monitor})
//   deliver(pngBytes, {clipboard, monitor})         sound + clipboard | thumbnail | file
//   destroy()

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GdkPixbuf from 'gi://GdkPixbuf';
import Mtk from 'gi://Mtk';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {MacshotSettings} from './settings.js';
import {displayOrder, fileName, uniquePath, joinPath} from './naming.js';
import {monitorIndexAt} from './selectionMath.js';

Gio._promisify(Shell.Screenshot.prototype, 'screenshot');
Gio._promisify(Shell.Screenshot.prototype, 'screenshot_area');
Gio._promisify(Shell.Screenshot.prototype, 'screenshot_window');
Gio._promisify(Shell.Screenshot.prototype, 'screenshot_stage_to_content');
Gio._promisify(Shell.Screenshot, 'composite_to_stream');
Gio._promisify(Gio.File.prototype, 'replace_contents_bytes_async', 'replace_contents_finish');

export const APP_ID = 'io.github.fineanmol.Macshot';
export const BUS_NAME = APP_ID;
export const OBJECT_PATH = '/io/github/fineanmol/Macshot';
export const INTERFACE = APP_ID;
export const THUMBNAIL_TITLE_PREFIX = 'macshot-thumbnail-';

const SHOW_THUMBNAIL_TIMEOUT_MS = 15000; // covers D-Bus activation of the Python app
const COMMIT_TIMEOUT_MS = 2000;
const FRAME_TIMEOUT_MS = 150;
const MAX_ISSUED = 1000;

/**
 * Resolves after the stage has painted a frame (on the view covering `rect`
 * when given), or after a short timeout. Use after hiding an overlay so the
 * next capture can't contain it.
 *
 * @param {object} [rect] - {x, y, width, height} in stage coords
 * @returns {Promise<void>}
 */
export function waitForFrame(rect = null) {
    return new Promise(resolve => {
        const stage = global.stage;
        let paintId = 0;
        let timeoutId = 0;
        const finish = () => {
            if (paintId)
                stage.disconnect(paintId);
            if (timeoutId)
                GLib.source_remove(timeoutId);
            paintId = timeoutId = 0;
            resolve();
        };
        paintId = stage.connect('after-paint', (_stage, view) => {
            if (rect && view?.get_layout) {
                try {
                    const l = view.get_layout();
                    const hit = l.x < rect.x + rect.width && rect.x < l.x + l.width &&
                        l.y < rect.y + rect.height && rect.y < l.y + l.height;
                    if (!hit)
                        return;
                } catch {
                    // fall through: any paint will do
                }
            }
            // Leave the paint cycle before resolving.
            GLib.idle_add(GLib.PRIORITY_HIGH, () => {
                finish();
                return GLib.SOURCE_REMOVE;
            });
            stage.disconnect(paintId);
            paintId = 0;
        });
        timeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, FRAME_TIMEOUT_MS, () => {
            timeoutId = 0;
            finish();
            return GLib.SOURCE_REMOVE;
        });
        stage.queue_redraw();
    });
}

function toGBytes(data) {
    if (data instanceof GLib.Bytes)
        return data;
    return new GLib.Bytes(data);
}

function toUint8Array(data) {
    if (data instanceof Uint8Array)
        return data;
    return data.toArray();
}

function streamBytes(stream) {
    stream.close(null);
    return stream.steal_as_bytes();
}

/**
 * Converts PNG bytes to JPEG, flattening transparency onto white.
 *
 * @param {GLib.Bytes} png
 * @returns {GLib.Bytes}
 */
function pngToJpeg(png) {
    const input = Gio.MemoryInputStream.new_from_bytes(png);
    let pixbuf = GdkPixbuf.Pixbuf.new_from_stream(input, null);
    input.close(null);
    if (pixbuf.get_has_alpha()) {
        const w = pixbuf.get_width();
        const h = pixbuf.get_height();
        const flat = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, false, 8, w, h);
        flat.fill(0xffffffff);
        pixbuf.composite(flat, 0, 0, w, h, 0, 0, 1, 1, GdkPixbuf.InterpType.NEAREST, 255);
        pixbuf = flat;
    }
    const [, buffer] = pixbuf.save_to_bufferv('jpeg', ['quality'], ['92']);
    return new GLib.Bytes(buffer);
}

/**
 * A view of a Capturer whose calls default to the given clipboard variant.
 * Explicit `{clipboard}` options still win. `.clipboard` tells which variant
 * this is. Handed to WindowPicker by selection.js.
 *
 * @param {Capturer} capturer
 * @param {boolean} clipboard
 * @returns {Capturer}
 */
export function withClipboard(capturer, clipboard) {
    const view = Object.create(capturer);
    view.clipboard = !!clipboard;
    view.captureArea = (x, y, w, h, opts = {}) =>
        capturer.captureArea(x, y, w, h, {clipboard, ...opts});
    view.captureScreens = (opts = {}) => capturer.captureScreens({clipboard, ...opts});
    view.captureWindow = (win, opts = {}) => capturer.captureWindow(win, {clipboard, ...opts});
    view.deliver = (bytes, opts = {}) => capturer.deliver(bytes, {clipboard, ...opts});
    view.captureMonitor = idx => capturer.captureMonitor(idx);
    view.commitPending = () => capturer.commitPending();
    view.destroy = () => {}; // the owner destroys the real Capturer
    return view;
}

export class Capturer {
    /**
     * @param {object} extension - the Extension (needs getSettings(); uses
     *   `extension.macshotSettings` when present)
     */
    constructor(extension) {
        this._extension = extension;
        this._settings = extension?.macshotSettings ?? new MacshotSettings(extension.getSettings());
        this._cancellable = new Gio.Cancellable();
        this._issued = new Set();
        this._tempCounter = 0;
        this.clipboard = false;
    }

    get settings() {
        return this._settings;
    }

    destroy() {
        this._cancellable?.cancel();
        this._cancellable = null;
        // _settings is kept: a capture still in flight when the extension is
        // disabled (e.g. screen lock) can then finish saving its file.
        this._issued?.clear();
        this._extension = null;
    }

    // ---------------------------------------------------------------- D-Bus

    _call(method, params, {autoStart = true, timeout = -1} = {}) {
        return new Promise((resolve, reject) => {
            Gio.DBus.session.call(
                BUS_NAME, OBJECT_PATH, INTERFACE, method, params, null,
                autoStart ? Gio.DBusCallFlags.NONE : Gio.DBusCallFlags.NO_AUTO_START,
                timeout, this._cancellable,
                (conn, res) => {
                    try {
                        resolve(conn.call_finish(res));
                    } catch (e) {
                        reject(e);
                    }
                });
        });
    }

    /**
     * Asks macshot-app to save every pending thumbnail now. Never rejects and
     * never starts the app; callers normally don't await it.
     *
     * @returns {Promise<boolean>} whether the app answered
     */
    commitPending() {
        return this._call('CommitPending', null, {autoStart: false, timeout: COMMIT_TIMEOUT_MS})
            .then(() => true, () => false);
    }

    // ----------------------------------------------------- feedback helpers

    playShutter() {
        if (!this._settings?.sound)
            return;
        try {
            global.display.get_sound_player().play_from_theme(
                'screen-capture', 'Screenshot taken', null);
        } catch (e) {
            console.warn(`macshot: shutter sound failed: ${e.message}`);
        }
    }

    /**
     * Hides our floating thumbnail windows while a capture runs (belt and
     * braces next to CommitPending). Returns a function restoring them.
     *
     * @returns {() => void}
     */
    hideThumbnails() {
        const hidden = [];
        for (const actor of global.get_window_actors()) {
            try {
                const win = actor.get_meta_window();
                if (!win || !actor.visible)
                    continue;
                const wmClass = win.get_wm_class() ?? '';
                const title = win.get_title() ?? '';
                if (wmClass !== APP_ID || !title.startsWith(THUMBNAIL_TITLE_PREFIX))
                    continue;
                const rec = {actor, alive: true};
                rec.id = actor.connect('destroy', () => {
                    rec.alive = false;
                });
                actor.hide();
                hidden.push(rec);
            } catch {
                // a window going away mid-iteration: ignore
            }
        }
        return () => {
            for (const rec of hidden) {
                if (!rec.alive)
                    continue;
                rec.actor.disconnect(rec.id);
                rec.actor.show();
            }
            hidden.length = 0;
        };
    }

    // ------------------------------------------------------------ shooting

    async _shootArea(x, y, w, h) {
        const shooter = new Shell.Screenshot();
        const stream = Gio.MemoryOutputStream.new_resizable();
        await shooter.screenshot_area(x, y, w, h, stream);
        return streamBytes(stream);
    }

    /**
     * Crops one monitor out of a stage capture, with the pointer drawn in.
     */
    async _compositeMonitor(stageShot, mon) {
        const {texture, scale, cursorTexture, cursorPoint, cursorScale} = stageShot;
        const stream = Gio.MemoryOutputStream.new_resizable();
        await Shell.Screenshot.composite_to_stream(
            texture,
            Math.round(mon.x * scale), Math.round(mon.y * scale),
            Math.round(mon.width * scale), Math.round(mon.height * scale),
            scale,
            cursorTexture, cursorPoint.x * scale, cursorPoint.y * scale, cursorScale,
            stream);
        return streamBytes(stream);
    }

    async _shootStage() {
        const shooter = new Shell.Screenshot();
        const [content, scale, cursorContent, cursorPoint, cursorScale] =
            await shooter.screenshot_stage_to_content();
        return {
            texture: content.get_texture(),
            scale,
            cursorTexture: cursorContent?.get_texture() ?? null,
            cursorPoint: cursorPoint ?? {x: 0, y: 0},
            cursorScale: cursorScale || 1,
        };
    }

    _monitors() {
        return Main.layoutManager.monitors ?? [];
    }

    _allSameScale(monitors) {
        const scales = monitors.map(m => m.geometry_scale ?? 1);
        return scales.every(s => s === scales[0]);
    }

    /**
     * PNG bytes of one monitor at its physical resolution.
     *
     * @param {number} monitorIndex
     * @returns {Promise<Uint8Array>}
     */
    async captureMonitor(monitorIndex) {
        const mon = this._monitors()[monitorIndex];
        if (!mon)
            throw new Error(`No monitor ${monitorIndex}`);
        const restore = this.hideThumbnails();
        try {
            const bytes = await this._shootMonitorBytes(mon, null);
            return toUint8Array(bytes);
        } finally {
            restore();
        }
    }

    async _shootMonitorBytes(mon, stageShot) {
        if (stageShot)
            return this._compositeMonitor(stageShot, mon);
        return this._shootArea(mon.x, mon.y, mon.width, mon.height);
    }

    /**
     * ⌘⇧3: every display, one file each (primary first, the rest get
     * ` (2)`, ` (3)` …). The clipboard variant copies only the primary display.
     *
     * @param {object} [opts]
     * @param {boolean} [opts.clipboard=false]
     * @returns {Promise<Array<string|null>>} final paths (null for clipboard)
     */
    async captureScreens({clipboard = false} = {}) {
        const date = new Date();
        this.commitPending();

        const monitors = this._monitors();
        if (!monitors.length)
            return [];
        const primary = Main.layoutManager.primaryIndex;
        let order = displayOrder(monitors.length, primary);
        if (clipboard)
            order = order.slice(0, 1);

        // Shoot every display before delivering anything, so neither the
        // sound nor the first thumbnail can end up in a later image.
        const restore = this.hideThumbnails();
        const shots = [];
        try {
            let stageShot = null;
            if (this._settings.showCursor && this._allSameScale(monitors)) {
                try {
                    stageShot = await this._shootStage();
                } catch (e) {
                    console.warn(`macshot: stage capture failed, no pointer: ${e.message}`);
                }
            }
            for (const idx of order)
                shots.push({idx, bytes: await this._shootMonitorBytes(monitors[idx], stageShot)});
        } finally {
            restore();
        }

        this.playShutter();
        const results = [];
        for (let k = 0; k < shots.length; k++) {
            results.push(await this.deliver(shots[k].bytes, {
                clipboard, monitor: shots[k].idx, date, index: k + 1, sound: false,
            }));
        }
        return results;
    }

    /**
     * ⌘⇧4: one rectangle in logical stage coordinates. The caller hides its
     * overlay and waits a frame first (see waitForFrame). Output is at the
     * physical resolution of the display the rectangle is on.
     *
     * @returns {Promise<string|null>} final path, null for clipboard
     */
    async captureArea(x, y, w, h, {clipboard = false, monitor} = {}) {
        const date = new Date();
        this.commitPending();
        [x, y, w, h] = [x, y, w, h].map(v => Math.round(v));
        if (w < 1 || h < 1)
            throw new Error(`Empty capture area ${w}×${h}`);

        if (monitor === undefined || monitor === null || monitor < 0)
            monitor = monitorIndexAt(this._monitors(), x + w / 2, y + h / 2);

        const restore = this.hideThumbnails();
        let bytes;
        try {
            bytes = await this._shootArea(x, y, w, h);
        } finally {
            restore();
        }
        return this.deliver(bytes, {clipboard, monitor, date});
    }

    /**
     * One window, complete even when covered, cropped to its frame, with the
     * macOS-like shadow (shadow.js, owner B) unless `shadow` is false.
     * `shadow` undefined means: shadow unless the `disable-shadow` setting is on.
     *
     * @returns {Promise<string|null>}
     */
    async captureWindow(metaWindow, {clipboard = false, shadow, monitor} = {}) {
        const date = new Date();
        this.commitPending();
        if (monitor === undefined || monitor === null || monitor < 0)
            monitor = metaWindow.get_monitor();
        if (shadow === undefined)
            shadow = !this._settings.disableShadow;

        let bytes;
        const restore = this.hideThumbnails();
        try {
            try {
                const {renderWindowPng} = await import('./shadow.js');
                bytes = toGBytes(await renderWindowPng(metaWindow, {shadow: !!shadow}));
            } catch (e) {
                console.warn(`macshot: shadow.js render failed (${e.message}); plain window capture`);
                bytes = await this._shootWindow(metaWindow);
            }
        } finally {
            restore();
        }
        return this.deliver(bytes, {clipboard, monitor, date});
    }

    async _shootWindow(metaWindow) {
        const actor = metaWindow.get_compositor_private();
        try {
            const frame = metaWindow.get_frame_rect();
            const buffer = metaWindow.get_buffer_rect();
            const clip = new Mtk.Rectangle({
                x: frame.x - buffer.x,
                y: frame.y - buffer.y,
                width: frame.width,
                height: frame.height,
            });
            const content = actor.paint_to_content(clip);
            const texture = content.get_texture();
            const scale = actor.get_resource_scale();
            const stream = Gio.MemoryOutputStream.new_resizable();
            await Shell.Screenshot.composite_to_stream(
                texture, 0, 0, -1, -1, scale, null, 0, 0, 1, stream);
            return streamBytes(stream);
        } catch (e) {
            console.warn(`macshot: paint_to_content failed (${e.message}), using screenshot_window`);
        }
        // Fallback: Shell.Screenshot only captures the focused window.
        metaWindow.activate(global.get_current_time());
        await waitForFrame();
        const shooter = new Shell.Screenshot();
        const stream = Gio.MemoryOutputStream.new_resizable();
        await shooter.screenshot_window(true, this._settings.showCursor, stream);
        return streamBytes(stream);
    }

    // ------------------------------------------------------------ delivery

    _tempDir() {
        const dir = joinPath(GLib.get_user_runtime_dir(), 'macshot');
        GLib.mkdir_with_parents(dir, 0o700);
        return dir;
    }

    _exists(path) {
        return this._issued.has(path) || GLib.file_test(path, GLib.FileTest.EXISTS);
    }

    /**
     * Picks the final path for a capture and reserves it for this session
     * (the file may only be written seconds later by macshot-app).
     */
    finalPath({date = new Date(), index = 1, ext} = {}) {
        const s = this._settings;
        const dir = s.ensureLocation();
        const base = fileName({
            prefix: s.name, includeDate: s.includeDate, date, ext: ext ?? s.type, index,
        });
        const path = uniquePath(dir, base, p => this._exists(p));
        if (this._issued.size >= MAX_ISSUED)
            this._issued.clear();
        this._issued.add(path);
        return path;
    }

    async _writeFile(path, bytes) {
        const file = Gio.File.new_for_path(path);
        await file.replace_contents_bytes_async(
            bytes, null, false, Gio.FileCreateFlags.REPLACE_DESTINATION, null);
    }

    /**
     * Common tail of every capture.
     *
     * @param {Uint8Array|GLib.Bytes} pngBytes
     * @param {object} [opts]
     * @param {boolean} [opts.clipboard=false]
     * @param {number} [opts.monitor=-1] - Main.layoutManager.monitors index
     * @param {Date} [opts.date] - capture time (for the name)
     * @param {number} [opts.index=1] - display number for ⌘⇧3
     * @param {boolean} [opts.sound=true] - false when already played
     * @returns {Promise<string|null>} final path, or null for the clipboard
     */
    async deliver(pngBytes, {clipboard = false, monitor = -1, date = new Date(),
        index = 1, sound = true} = {}) {
        const png = toGBytes(pngBytes);
        if (sound)
            this.playShutter();

        // Every capture lands on the clipboard (only the main display's for ⌘⇧3), so it can be
        // pasted straight away; the plain variant also keeps its thumbnail and file.
        if (clipboard || index === 1)
            St.Clipboard.get_default().set_content(St.ClipboardType.CLIPBOARD, 'image/png', png);
        if (clipboard)
            return null;

        const s = this._settings;
        let bytes = png;
        let ext = 'png';
        if (s.type === 'jpg') {
            try {
                bytes = pngToJpeg(png);
                ext = 'jpg';
            } catch (e) {
                console.warn(`macshot: JPEG conversion failed, saving PNG: ${e.message}`);
            }
        }
        const finalPath = this.finalPath({date, index, ext});

        if (s.showThumbnail) {
            let temp = null;
            try {
                const path = joinPath(this._tempDir(),
                    `capture-${Date.now()}-${++this._tempCounter}.${ext}`);
                await this._writeFile(path, bytes);
                temp = path; // set only once the temp file exists
                await this._call('ShowThumbnail',
                    new GLib.Variant('(ssi)', [temp, finalPath, monitor ?? -1]),
                    {timeout: SHOW_THUMBNAIL_TIMEOUT_MS});
                return finalPath;
            } catch (e) {
                console.warn(`macshot: ShowThumbnail failed (${e.message}); saving directly`);
                if (temp) {
                    try {
                        const src = Gio.File.new_for_path(temp);
                        if (src.query_exists(null)) {
                            src.move(Gio.File.new_for_path(finalPath),
                                Gio.FileCopyFlags.OVERWRITE, null, null);
                            return finalPath;
                        }
                        // The temp file is gone: the app received the call
                        // (e.g. a reply timeout) and owns it now; it may have
                        // been dragged away, so don't write final_path.
                        return finalPath;
                    } catch (moveErr) {
                        console.warn(`macshot: moving ${temp} failed: ${moveErr.message}`);
                    }
                }
            }
        }

        await this._writeFile(finalPath, bytes);
        return finalPath;
    }
}
