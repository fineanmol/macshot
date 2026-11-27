// macshot: places macshot-app's floating thumbnail windows (PLAN §1.5, CONTRACTS "thumbnailPlacer").
//
// Wayland clients can't position themselves, so the extension does it: every window whose app id
// is io.github.fineanmol.Macshot and whose title starts with "macshot-thumbnail-" is moved to the
// bottom-right of the display the capture came from (the visible card 16 px from the edges), stacked upward by its
// stack_index, kept above other windows and on every workspace, and kept out of Alt+Tab and the
// overview.
//
// Alt+Tab / overview exclusion: gnome-shell filters both on MetaWindow:skip-taskbar (altTab.js
// getWindows(), workspace.js _isOverviewWindow()), and get_tab_list() leaves skip-taskbar windows
// out too. The property is read-only from JS and a GTK4 client on Wayland has no way to request
// it, but Meta.Window.set_type() is public: mutter recomputes the window's features from its
// type and forces skip-taskbar (and skip-pager) for UTILITY windows. So thumbnails are retyped as
// UTILITY. If a future mutter stops doing that, `skip_taskbar` stays false and a warning is logged.
//
// Position, monitor and stack slot come from the app's ThumbnailWindowReady(title, monitor,
// stack_index) D-Bus signal; window-created / shown / size changes re-place the window so it
// stays anchored bottom-right even if it resizes after mapping.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

let Meta = null;
try {
    Meta = (await import('gi://Meta')).default;
} catch {
    // Outside gnome-shell (unit tests): only the pure helpers are usable.
}

export const APP_ID = 'io.github.fineanmol.Macshot';
export const TITLE_PREFIX = 'macshot-thumbnail-';
// Distance from the visible card to the work-area edges, and between stacked cards.
export const MARGIN = 16;
export const GAP = 16;
// The thumbnail window includes a transparent margin around the card for its drop shadow. Keep
// in sync with SHADOW_MARGIN in app/macshot/thumbnail/geometry.py (logical px). Placement works
// on the window frame, so the margin is subtracted to put the *card* MARGIN px from the edges.
export const SHADOW_MARGIN = 14;

const BUS_PATH = '/io/github/fineanmol/Macshot';
const BUS_IFACE = 'io.github.fineanmol.Macshot';

// ---- Pure helpers ------------------------------------------------------------------------------

/**
 * @param {string|null} title
 * @returns {number|null} the <n> in "macshot-thumbnail-<n>", or null
 */
export function parseThumbnailTitle(title) {
    if (typeof title !== 'string' || !title.startsWith(TITLE_PREFIX))
        return null;
    const rest = title.slice(TITLE_PREFIX.length);
    if (!/^\d+$/.test(rest))
        return null;
    return Number(rest);
}

/**
 * @param {object} info
 * @param {string|null} info.wmClass
 * @param {string|null} [info.appId] - gtk application id, if known
 * @param {string|null} info.title
 * @returns {boolean}
 */
export function isThumbnailWindow({wmClass, appId = null, title}) {
    if (wmClass !== APP_ID && appId !== APP_ID)
        return false;
    return parseThumbnailTitle(title) !== null;
}

/**
 * Frame position for a thumbnail: bottom-right of the work area, slot 0 at the bottom, each
 * higher slot above the ones below it. `width`/`height` are the window's (card plus the shadow
 * margin on every side); the visible card ends up `margin` px from the right and bottom edges
 * and `gap` px from the card below.
 *
 * @param {object} p
 * @param {{x: number, y: number, width: number, height: number}} p.workArea
 * @param {number} p.width - frame width
 * @param {number} p.height - frame height
 * @param {number} [p.stackIndex] - 0 = bottom slot
 * @param {Array<number|undefined>} [p.lowerHeights] - heights of slots 0..stackIndex-1;
 *   missing entries are assumed to be `height`
 * @param {number} [p.margin]
 * @param {number} [p.gap]
 * @param {number} [p.shadowMargin] - transparent margin of the window around the card
 * @returns {{x: number, y: number}}
 */
export function thumbnailPosition({workArea, width, height, stackIndex = 0, lowerHeights = [],
    margin = MARGIN, gap = GAP, shadowMargin = SHADOW_MARGIN}) {
    const sm = Math.max(0, shadowMargin);
    let below = 0;
    // Each lower window's card is its height minus both shadow margins.
    for (let i = 0; i < Math.max(0, stackIndex); i++)
        below += (lowerHeights[i] ?? height) - 2 * sm + gap;
    let x = workArea.x + workArea.width - margin - width + sm;
    let y = workArea.y + workArea.height - margin - height + sm - below;
    // Never put the card outside the work area on the top/left, even for a tall stack.
    x = Math.max(workArea.x - sm, x);
    y = Math.max(workArea.y - sm, y);
    return {x: Math.round(x), y: Math.round(y)};
}

// ---- Shell side ----------------------------------------------------------------------------

export class ThumbnailPlacer {
    constructor() {
        this._windows = new Map(); // Meta.Window -> {signals: number[], actorSignals: [actor, id][]}
        this._pending = new Map(); // Meta.Window -> signal ids while waiting for title/class
        this._info = new Map(); // title -> {monitor, stackIndex}
        this._displaySignals = [];
        this._dbusSignal = 0;
        this._idleId = 0;
        this._enabled = false;
    }

    enable() {
        if (this._enabled)
            return;
        this._enabled = true;
        const display = global.display;
        this._displaySignals = [
            display.connect('window-created', (_d, win) => this._consider(win)),
            display.connect('workareas-changed', () => this._placeAll()),
        ];
        this._dbusSignal = Gio.DBus.session.signal_subscribe(
            null, BUS_IFACE, 'ThumbnailWindowReady', BUS_PATH, null,
            Gio.DBusSignalFlags.NONE,
            (_conn, _sender, _path, _iface, _signal, params) => {
                const [title, monitor, stackIndex] = params.deepUnpack();
                this._onReady(title, monitor, stackIndex);
            });
        for (const actor of global.get_window_actors())
            this._consider(actor.get_meta_window());
    }

    disable() {
        if (!this._enabled)
            return;
        this._enabled = false;
        for (const id of this._displaySignals)
            global.display.disconnect(id);
        this._displaySignals = [];
        if (this._dbusSignal) {
            Gio.DBus.session.signal_unsubscribe(this._dbusSignal);
            this._dbusSignal = 0;
        }
        if (this._idleId) {
            GLib.source_remove(this._idleId);
            this._idleId = 0;
        }
        for (const [win, ids] of this._pending)
            ids.forEach(id => win.disconnect(id));
        this._pending.clear();
        for (const win of [...this._windows.keys()])
            this._forget(win);
        this._info.clear();
    }

    _consider(win) {
        if (!win || this._windows.has(win))
            return;
        if (this._matches(win)) {
            this._stopWaiting(win);
            this._adopt(win);
            return;
        }
        const cls = win.get_wm_class();
        if (cls && cls !== APP_ID) {
            this._stopWaiting(win);
            return;
        }
        // Wayland clients often set the title (and app id) right after the window appears.
        // Only wait on windows that are (or may still become) ours.
        const wmClass = win.get_wm_class();
        if (this._pending.has(win) || (wmClass && wmClass !== APP_ID))
            return;
        const recheck = () => this._consider(win);
        this._pending.set(win, [
            win.connect('notify::title', recheck),
            win.connect('notify::wm-class', recheck),
            win.connect('unmanaged', () => this._stopWaiting(win)),
        ]);
    }

    _stopWaiting(win) {
        const ids = this._pending.get(win);
        if (!ids)
            return;
        ids.forEach(id => win.disconnect(id));
        this._pending.delete(win);
    }

    _matches(win) {
        let appId = null;
        try {
            appId = win.get_gtk_application_id?.() ?? null;
        } catch {}
        return isThumbnailWindow({wmClass: win.get_wm_class(), appId, title: win.get_title()});
    }

    _adopt(win) {
        const entry = {signals: [], actorSignals: []};
        this._windows.set(win, entry);

        this._hideFromSwitchers(win);

        // make_above() on a window that isn't in the stack yet (just created, not shown) trips
        // mutter's "window->stack_position >= 0" assertion, so wait until it is shown.
        const keepAbove = () => {
            if (entry.keptAbove)
                return;
            entry.keptAbove = true;
            try {
                win.make_above();
                win.stick();
            } catch (e) {
                logError(e, 'macshot: could not keep thumbnail above');
            }
        };
        const place = () => this._place(win);
        const onShown = () => {
            if (!this._windows.has(win))
                return;
            keepAbove();
            place();
        };
        entry.signals.push(
            win.connect('shown', onShown),
            win.connect('size-changed', place),
            // On Wayland mutter can apply its own initial placement after our move (when the
            // client acks an earlier configure), putting the thumbnail back at the work area's
            // top-left. Put it back on the next idle; _place() is a no-op once it is in place.
            win.connect('position-changed', () => {
                if (entry.replaceId || !this._windows.has(win))
                    return;
                entry.replaceId = GLib.idle_add(GLib.PRIORITY_HIGH, () => {
                    entry.replaceId = 0;
                    place();
                    return GLib.SOURCE_REMOVE;
                });
            }),
            win.connect('notify::title', () => {
                if (!this._matches(win))
                    this._forget(win);
                else
                    place();
            }),
            win.connect('unmanaged', () => {
                this._info.delete(win.get_title());
                this._forget(win);
            }));
        // The window actor is destroyed (and its JS wrapper disposed) before the window emits
        // 'unmanaged', so drop the actor's handlers when it goes rather than disconnecting from
        // a dead actor in _forget().
        const actor = win.get_compositor_private();
        if (actor) {
            entry.actorSignals.push(
                [actor, actor.connect('first-frame', onShown)],
                [actor, actor.connect('destroy', () => {
                    entry.actorSignals = [];
                })]);
        }
        if (actor?.is_mapped())
            keepAbove();
        place();
    }

    _hideFromSwitchers(win) {
        if (win.skip_taskbar)
            return;
        if (Meta && typeof win.set_type === 'function') {
            try {
                win.set_type(Meta.WindowType.UTILITY);
            } catch (e) {
                logError(e, 'macshot: set_type failed');
            }
        }
        if (!win.skip_taskbar)
            console.warn('macshot: thumbnail window still has skip-taskbar=false; it may show in Alt+Tab');
    }

    _forget(win) {
        const entry = this._windows.get(win);
        if (!entry)
            return;
        this._windows.delete(win);
        if (entry.replaceId) {
            GLib.source_remove(entry.replaceId);
            entry.replaceId = 0;
        }
        for (const id of entry.signals) {
            try {
                win.disconnect(id);
            } catch {}
        }
        for (const [actor, id] of entry.actorSignals) {
            try {
                actor.disconnect(id);
            } catch {}
        }
    }

    _onReady(title, monitor, stackIndex) {
        if (!this._enabled)
            return;
        this._info.set(title, {monitor, stackIndex});
        // Entries are dropped when their window is unmanaged. Pruning here against the adopted
        // windows would race a second Ready signal arriving before the first window is adopted,
        // so only cap the map as a safety net (titles are unique per app run).
        if (this._info.size > 64) {
            const live = new Set([...this._windows.keys()].map(w => w.get_title()));
            for (const t of this._info.keys()) {
                if (t !== title && !live.has(t))
                    this._info.delete(t);
            }
        }
        let found = false;
        for (const win of this._windows.keys()) {
            if (win.get_title() === title) {
                this._place(win);
                found = true;
            }
        }
        if (!found) {
            // The signal can beat window-created's title update: look again on the next idle.
            if (!this._idleId) {
                this._idleId = GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                    this._idleId = 0;
                    if (this._enabled) {
                        for (const actor of global.get_window_actors())
                            this._consider(actor.get_meta_window());
                    }
                    return GLib.SOURCE_REMOVE;
                });
            }
        }
    }

    _placeAll() {
        for (const win of this._windows.keys())
            this._place(win);
    }

    _place(win) {
        if (!this._windows.has(win))
            return;
        const title = win.get_title();
        const nMonitors = global.display.get_n_monitors();
        const info = this._info.get(title);
        let monitor = info?.monitor ?? win.get_monitor();
        if (!(monitor >= 0 && monitor < nMonitors))
            monitor = global.display.get_primary_monitor();
        const stackIndex = info?.stackIndex ?? 0;

        const frame = win.get_frame_rect();
        if (frame.width <= 0 || frame.height <= 0)
            return;

        // Heights of the thumbnails below this one on the same monitor.
        const lowerHeights = [];
        for (const other of this._windows.keys()) {
            const oi = this._info.get(other.get_title());
            if (other === win || !oi || oi.monitor !== monitor || oi.stackIndex >= stackIndex)
                continue;
            lowerHeights[oi.stackIndex] = other.get_frame_rect().height;
        }

        const workArea = win.get_work_area_for_monitor(monitor);
        const {x, y} = thumbnailPosition({
            workArea, width: frame.width, height: frame.height, stackIndex, lowerHeights,
        });
        if (frame.x !== x || frame.y !== y)
            win.move_frame(true, x, y);
    }
}
