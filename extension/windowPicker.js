// macshot: window mode (PLAN §1.3). Opened by selection.js when Space is pressed before a drag.
//
// The pointer becomes a camera; the window (or top bar, dock, open shell menu) under it gets a
// translucent blue highlight. Click captures it complete, even if covered, with a macOS-like
// shadow (shadow.js); Alt+click or the `disable-shadow` setting leaves the shadow out. Space goes
// back to crosshair mode via onDone('selection'), Esc cancels via onDone(null).
//
// Shell modules are imported with top-level await inside try/catch so the pure helpers below can
// be unit tested in plain gjs, where gi://Meta, gi://St, … and resource:///org/gnome/shell aren't
// available.

import GLib from 'gi://GLib';

import {renderWindowPng} from './shadow.js';

let Clutter = null, Meta = null, Shell = null, St = null, Main = null;
try {
    Clutter = (await import('gi://Clutter')).default;
    Meta = (await import('gi://Meta')).default;
    Shell = (await import('gi://Shell')).default;
    St = (await import('gi://St')).default;
    Main = await import('resource:///org/gnome/shell/ui/main.js');
} catch {
    // Outside gnome-shell (unit tests): only the pure helpers are usable.
}

export const THUMBNAIL_APP_ID = 'io.github.fineanmol.Macshot';
export const THUMBNAIL_TITLE_PREFIX = 'macshot-thumbnail-';

const HIGHLIGHT_STYLE = 'background-color: rgba(64, 140, 255, 0.32);';
const CAMERA_ICON = 'camera-photo-symbolic';
const CAMERA_STYLE = 'color: #f2f2f2; icon-shadow: 0 1px 3px rgba(0, 0, 0, 0.9);';
// A desktop window covering the whole monitor (desktop icons extension) isn't a window to pick.
const SKIP_WINDOW_TYPES = ['DESKTOP'];

// ---- Pure helpers ------------------------------------------------------------------------------

/**
 * @param {{x: number, y: number, width: number, height: number}} r
 * @param {number} x
 * @param {number} y
 * @returns {boolean}
 */
export function rectContains(r, x, y) {
    return r.width > 0 && r.height > 0 &&
        x >= r.x && y >= r.y && x < r.x + r.width && y < r.y + r.height;
}

/**
 * First target (ordered topmost first) whose rect contains the point.
 *
 * @template T
 * @param {Array<T & {rect: {x: number, y: number, width: number, height: number}}>} targets
 * @param {number} x
 * @param {number} y
 * @returns {T|null}
 */
export function pickTopmost(targets, x, y) {
    for (const t of targets) {
        if (rectContains(t.rect, x, y))
            return t;
    }
    return null;
}

/**
 * Whether a window can be picked, from plain facts about it.
 *
 * @param {object} info
 * @param {string} info.typeName - Meta.WindowType key, e.g. 'NORMAL'
 * @param {boolean} info.minimized
 * @param {boolean} info.visible - actor visible and showing on its workspace
 * @param {boolean} info.onActiveWorkspace - or on all workspaces, or no workspace (popups)
 * @param {string|null} info.wmClass
 * @param {string|null} info.title
 * @returns {boolean}
 */
export function isPickableWindow(info) {
    if (info.minimized || !info.visible || !info.onActiveWorkspace)
        return false;
    if (SKIP_WINDOW_TYPES.includes(info.typeName))
        return false;
    if (info.wmClass === THUMBNAIL_APP_ID && (info.title ?? '').startsWith(THUMBNAIL_TITLE_PREFIX))
        return false;
    return true;
}

/**
 * Read the `disable-shadow` setting from a Gio.Settings or a typed settings wrapper.
 *
 * @param {object|null} settings
 * @returns {boolean}
 */
export function readDisableShadow(settings) {
    if (!settings)
        return false;
    if (typeof settings.get_boolean === 'function')
        return settings.get_boolean('disable-shadow');
    for (const key of ['disableShadow', 'disable_shadow']) {
        const v = settings[key];
        if (typeof v === 'function')
            return Boolean(v.call(settings));
        if (typeof v === 'boolean')
            return v;
    }
    if (typeof settings.get === 'function') {
        const v = settings.get('disable-shadow');
        if (typeof v === 'boolean')
            return v;
    }
    return false;
}

/**
 * Whether the window gets a shadow: not when Alt is held or the setting disables it.
 *
 * @param {boolean} altHeld
 * @param {boolean} disableShadow
 * @returns {boolean}
 */
export function wantsShadow(altHeld, disableShadow) {
    return !altHeld && !disableShadow;
}

// ---- Shell side ----------------------------------------------------------------------------

function windowTypeName(type) {
    for (const [k, v] of Object.entries(Meta.WindowType)) {
        if (v === type)
            return k;
    }
    return 'NORMAL';
}

function actorRect(actor) {
    const [x, y] = actor.get_transformed_position();
    const [width, height] = actor.get_transformed_size();
    return {x, y, width, height};
}

function waitForRedraw() {
    return new Promise(resolve => {
        let done = false;
        const finish = () => {
            if (done)
                return;
            done = true;
            global.stage.disconnect(id);
            GLib.source_remove(timeout);
            // One more idle so the frame that no longer has our overlay is the one read back.
            GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                resolve();
                return GLib.SOURCE_REMOVE;
            });
        };
        const id = global.stage.connect('after-paint', finish);
        const timeout = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 100, () => {
            finish();
            return GLib.SOURCE_REMOVE;
        });
        global.stage.queue_redraw();
    });
}

export class WindowPicker {
    /**
     * @param {object} params
     * @param {object} params.settings - Gio.Settings or settings.js wrapper
     * @param {object} params.capture - capture.js Capturer
     * @param {function(null|'selection'): void} params.onDone - null: finished or cancelled,
     *   'selection': Space pressed, go back to crosshair mode
     * @param {boolean} [params.clipboard] - ⌃ variant (may also be given to open()); defaults to
     *   `capture.clipboard`, which capture.js's withClipboard() view sets
     */
    constructor({settings, capture, onDone, clipboard}) {
        this._settings = settings;
        this._capture = capture;
        this._onDone = onDone ?? (() => {});
        this._clipboard = Boolean(clipboard ?? capture?.clipboard ?? false);
        this._overlay = null;
        this._highlight = null;
        this._camera = null;
        this._grab = null;
        this._target = null;
        this._pressTarget = null;
        this._busy = false;
    }

    /**
     * @param {number} [monitorIndex] - display the shortcut started on. Window mode spans every
     *   display (like macOS), so this only matters before the pointer first moves.
     * @param {object} [opts]
     * @param {boolean} [opts.clipboard]
     */
    open(monitorIndex = -1, {clipboard} = {}) {
        if (this._overlay)
            return;
        if (clipboard !== undefined)
            this._clipboard = Boolean(clipboard);
        this._monitorIndex = monitorIndex;

        const overlay = new St.Widget({
            name: 'macshotWindowPicker',
            reactive: true,
            can_focus: true,
            x: 0,
            y: 0,
        });
        overlay.add_constraint(new Clutter.BindConstraint({
            source: global.stage,
            coordinate: Clutter.BindCoordinate.ALL,
        }));
        this._highlight = new St.Widget({style: HIGHLIGHT_STYLE, visible: false});
        overlay.add_child(this._highlight);
        this._camera = new St.Icon({
            icon_name: CAMERA_ICON,
            icon_size: Math.round(Meta.prefs_get_cursor_size() * 1.25),
            style: CAMERA_STYLE,
        });
        overlay.add_child(this._camera);

        Main.uiGroup.add_child(overlay);
        Main.uiGroup.set_child_above_sibling(overlay, null);
        this._overlay = overlay;

        overlay.connect('motion-event', (_a, event) => {
            const [x, y] = event.get_coords();
            this._update(x, y);
            return Clutter.EVENT_STOP;
        });
        overlay.connect('button-press-event', (_a, event) => {
            if (event.get_button() === Clutter.BUTTON_PRIMARY)
                this._pressTarget = this._target;
            return Clutter.EVENT_STOP;
        });
        overlay.connect('button-release-event', (_a, event) => {
            if (event.get_button() !== Clutter.BUTTON_PRIMARY)
                return Clutter.EVENT_STOP;
            const [x, y] = event.get_coords();
            this._update(x, y);
            const target = this._target;
            const pressed = this._pressTarget;
            this._pressTarget = null;
            if (target && pressed && target.key === pressed.key) {
                const alt = (event.get_state() & Clutter.ModifierType.MOD1_MASK) !== 0;
                this._captureTarget(target, alt);
            }
            return Clutter.EVENT_STOP;
        });
        overlay.connect('key-press-event', (_a, event) => {
            const sym = event.get_key_symbol();
            // The Space that opened window mode may still be auto-repeating: don't bounce back.
            const repeatFlag = Clutter.EventFlags?.FLAG_REPEATED ?? 0;
            if (sym === Clutter.KEY_space && (event.get_flags() & repeatFlag))
                return Clutter.EVENT_STOP;
            if (sym === Clutter.KEY_Escape) {
                this._finish(null);
            } else if (sym === Clutter.KEY_space) {
                this._finish('selection');
            }
            return Clutter.EVENT_STOP;
        });
        overlay.connect('destroy', () => {
            // Destroyed from outside (not via close()/_finish()): release and report a cancel so
            // selection.js doesn't stay stuck in window state.
            if (this._overlay === overlay) {
                this._teardown(false);
                if (!this._busy)
                    this._onDone(null);
            }
        });

        this._grab = Main.pushModal(overlay, {actionMode: Shell.ActionMode.POPUP});
        overlay.set_cursor_type(Clutter.CursorType.NONE);
        overlay.grab_key_focus();

        const [px, py] = global.get_pointer();
        this._update(px, py);
    }

    /** Remove the overlay without calling onDone (e.g. extension disabled). */
    close() {
        this._teardown(true);
    }

    _teardown(destroyOverlay) {
        const overlay = this._overlay;
        this._overlay = null;
        if (this._grab) {
            Main.popModal(this._grab);
            this._grab = null;
        }
        this._highlight = null;
        this._camera = null;
        this._target = null;
        this._pressTarget = null;
        if (overlay && destroyOverlay)
            overlay.destroy();
    }

    _finish(result) {
        this._teardown(true);
        this._onDone(result);
    }

    _update(x, y) {
        if (!this._overlay)
            return;
        const size = this._camera.icon_size;
        this._camera.set_position(Math.round(x - size / 2), Math.round(y - size / 2));

        const target = pickTopmost(this._targets(), x, y);
        this._target = target;
        if (!target) {
            this._highlight.hide();
            return;
        }
        const r = target.rect;
        this._highlight.set_position(Math.round(r.x), Math.round(r.y));
        this._highlight.set_size(Math.round(r.width), Math.round(r.height));
        this._highlight.show();
    }

    /** Pickable surfaces, topmost first: shell menus, then top bar/dock, then windows. */
    _targets() {
        const targets = [];
        const overlay = this._overlay;
        const uiGroup = Main.layoutManager.uiGroup;
        const lm = Main.layoutManager;
        const excluded = new Set([overlay, lm.overviewGroup, lm.screenShieldGroup,
            lm.screenshotUIGroup, lm.modalDialogGroup, global.window_group,
            global.top_window_group].filter(Boolean));

        // Open shell popup menus (BoxPointers sit directly in uiGroup).
        const children = uiGroup.get_children().reverse();
        for (const child of children) {
            if (excluded.has(child) || !child.is_mapped() || child.opacity === 0)
                continue;
            if (child.has_style_class_name?.('popup-menu-boxpointer') ||
                child.has_style_class_name?.('popup-menu')) {
                targets.push({key: child, kind: 'chrome', actor: child, rect: actorRect(child)});
            }
        }

        // Tracked chrome: the top bar, the dock and similar (private list, used defensively).
        const tracked = (lm._trackedActors ?? []).map(t => t.actor).filter(Boolean);
        const chrome = tracked.filter(a =>
            !excluded.has(a) && a.is_mapped() && a.opacity > 0 && a.width > 0 && a.height > 0);
        chrome.sort((a, b) => {
            // Topmost first by position among uiGroup's children where possible.
            const ia = children.findIndex(c => c === a || c.contains(a));
            const ib = children.findIndex(c => c === b || c.contains(b));
            return (ia < 0 ? 1e6 : ia) - (ib < 0 ? 1e6 : ib);
        });
        for (const a of chrome) {
            const rect = actorRect(a);
            const mon = lm.monitors[lm.findIndexForActor(a)];
            // Skip anything covering most of a monitor (backgrounds, overview, lightboxes).
            if (mon && rect.width * rect.height > 0.8 * mon.width * mon.height)
                continue;
            targets.push({key: a, kind: 'chrome', actor: a, rect});
        }

        // Windows, top of the stack first.
        const ws = global.workspace_manager.get_active_workspace();
        const actors = global.get_window_actors().slice().reverse();
        for (const actor of actors) {
            const win = actor.get_meta_window?.() ?? actor.metaWindow;
            if (!win)
                continue;
            const winWs = win.get_workspace();
            const info = {
                typeName: windowTypeName(win.get_window_type()),
                minimized: win.minimized,
                visible: actor.visible && win.showing_on_its_workspace(),
                onActiveWorkspace: !winWs || winWs === ws || win.is_on_all_workspaces(),
                wmClass: win.get_wm_class(),
                title: win.get_title(),
            };
            if (!isPickableWindow(info))
                continue;
            const f = win.get_frame_rect();
            targets.push({
                key: win, kind: 'window', window: win,
                rect: {x: f.x, y: f.y, width: f.width, height: f.height},
            });
        }
        return targets;
    }

    async _captureTarget(target, altHeld) {
        if (this._busy)
            return;
        this._busy = true;
        const clipboard = this._clipboard;
        const capture = this._capture;
        this._teardown(true);
        try {
            if (target.kind === 'window') {
                const win = target.window;
                const shadow = wantsShadow(altHeld, readDisableShadow(this._settings));
                const monitor = win.get_monitor();
                if (typeof capture.captureWindow === 'function') {
                    await capture.captureWindow(win, {clipboard, shadow, monitor});
                } else {
                    const png = await renderWindowPng(win, {shadow});
                    await capture.deliver(png, {clipboard, monitor});
                }
            } else {
                // Shell chrome has no window to paint on its own: capture its area of the screen
                // once our overlay is gone from the frame.
                await waitForRedraw();
                const r = target.rect;
                const monitor = Main.layoutManager.findIndexForActor(target.actor);
                await capture.captureArea(Math.round(r.x), Math.round(r.y),
                    Math.round(r.width), Math.round(r.height), {clipboard, monitor});
            }
        } catch (e) {
            logError(e, 'macshot: window capture failed');
        } finally {
            this._busy = false;
            this._onDone(null);
        }
    }
}
