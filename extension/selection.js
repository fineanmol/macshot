// ⌘⇧4: crosshair over the live screen, drag a rectangle, capture it.
//
// The screen is never frozen: the overlay is a transparent full-stage actor
// that draws the dimming, the selection border and the label on top of the
// live desktop. On release it is hidden, one frame is painted without it,
// and only then Shell.Screenshot.screenshot_area runs (via Capturer).
//
// Space before dragging hands off to windowPicker.js (owner B):
//   new WindowPicker({settings, capture, onDone}).open(monitorIndex)
//   onDone('selection') → back to the crosshair, onDone(null) → done.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {
    SelectionModel, crosshairLabel, dimRects, isEmptyRect, labelPosition,
    monitorIndexAt, relativePoint, sizeInPoints, sizeLabel,
} from './selectionMath.js';
import {waitForFrame, withClipboard} from './capture.js';

const DIM_STYLE = 'background-color: rgba(0, 0, 0, 0.28);';
const BORDER_STYLE = 'border: 1px solid rgba(255, 255, 255, 0.85);' +
    'box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.25);';
const LABEL_STYLE = 'font-size: 11px; font-weight: bold; color: white;' +
    'background-color: rgba(0, 0, 0, 0.62); border-radius: 4px; padding: 2px 6px;' +
    'text-align: right;';

const SHIFT_KEYS = new Set([Clutter.KEY_Shift_L, Clutter.KEY_Shift_R]);
const ALT_KEYS = new Set([Clutter.KEY_Alt_L, Clutter.KEY_Alt_R, Clutter.KEY_Meta_L,
    Clutter.KEY_Meta_R]);

function isRepeat(event) {
    try {
        return (event.get_flags() & Clutter.EventFlags.FLAG_REPEATED) !== 0;
    } catch {
        return false;
    }
}

function setGeometry(actor, r) {
    actor.set_position(r.x, r.y);
    actor.set_size(Math.max(0, r.width), Math.max(0, r.height));
    actor.visible = r.width > 0 && r.height > 0;
}

/**
 * One ⌘⇧4 session: crosshair → drag → capture, or Space → window mode and
 * possibly back. Create, call open(), and forget; onClosed runs once at the end.
 */
export class SelectionSession {
    /**
     * @param {object} params
     * @param {import('./settings.js').MacshotSettings} params.settings
     * @param {import('./capture.js').Capturer} params.capturer
     * @param {boolean} [params.clipboard=false] - the ⌃ variant
     * @param {() => void} [params.onClosed]
     */
    constructor({settings, capturer, clipboard = false, onClosed = null}) {
        this._settings = settings;
        this._capturer = capturer;
        this._clipboard = clipboard;
        this._onClosed = onClosed;
        this._overlay = null;
        this._grab = null;
        this._picker = null;
        this._closed = false;
        this._monitorsChangedId = 0;
    }

    get active() {
        return !this._closed;
    }

    /**
     * Shows the crosshair. Returns false when the overlay couldn't grab input.
     *
     * @returns {boolean}
     */
    open() {
        if (this._closed)
            return false;
        // Commit any floating thumbnail now so it is gone before the capture.
        this._capturer.commitPending();
        if (!this._monitorsChangedId) {
            this._monitorsChangedId = Main.layoutManager.connect('monitors-changed',
                () => this.close());
        }
        return this._openOverlay();
    }

    /** Cancels everything (Esc, disable, monitors changed). */
    close() {
        if (this._closed)
            return;
        this._closed = true;
        this._destroyOverlay();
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
        const cb = this._onClosed;
        this._onClosed = null;
        cb?.();
    }

    destroy() {
        this.close();
    }

    // -------------------------------------------------------------- overlay

    _openOverlay() {
        this._state = 'crosshair';
        this._model = null;
        this._dragMonitor = null;
        this._dragMonitorIndex = -1;
        this._space = false;
        this._shift = false;
        this._alt = false;
        this._uiScale = St.ThemeContext.get_for_stage(global.stage).scale_factor || 1;

        const overlay = new St.Widget({
            name: 'macshotSelectionOverlay',
            reactive: true,
            can_focus: true,
            x: 0,
            y: 0,
            width: global.stage.width,
            height: global.stage.height,
        });
        this._dims = [0, 1, 2, 3].map(() => {
            const d = new St.Widget({style: DIM_STYLE, visible: false});
            overlay.add_child(d);
            return d;
        });
        this._border = new St.Widget({style: BORDER_STYLE, visible: false});
        overlay.add_child(this._border);
        this._label = new St.Label({style: LABEL_STYLE, visible: false});
        this._label.clutter_text.line_alignment = Pango.Alignment.RIGHT;
        overlay.add_child(this._label);

        overlay.connect('button-press-event', (_a, e) => this._onPress(e));
        overlay.connect('button-release-event', (_a, e) => this._onRelease(e));
        overlay.connect('motion-event', (_a, e) => this._onMotion(e));
        overlay.connect('key-press-event', (_a, e) => this._onKeyPress(e));
        overlay.connect('key-release-event', (_a, e) => this._onKeyRelease(e));
        overlay.connect('touch-event', () => Clutter.EVENT_STOP);
        overlay.connect('scroll-event', () => Clutter.EVENT_STOP);

        Main.uiGroup.add_child(overlay);
        Main.uiGroup.set_child_above_sibling(overlay, null);
        this._overlay = overlay;

        try {
            this._grab = Main.pushModal(overlay, {actionMode: Shell.ActionMode.POPUP});
        } catch (e) {
            logError(e, 'macshot: could not grab input for the selection');
            this._grab = null;
        }
        if (!this._grab) {
            this.close();
            return false;
        }
        overlay.grab_key_focus();
        overlay.set_cursor_type(Clutter.CursorType.CROSSHAIR);

        const [px, py] = global.get_pointer();
        this._updateCrosshair(px, py);
        return true;
    }

    _destroyOverlay() {
        if (this._grab) {
            const grab = this._grab;
            this._grab = null;
            try {
                Main.popModal(grab);
            } catch (e) {
                logError(e, 'macshot: popModal');
            }
        }
        if (this._overlay) {
            this._overlay.set_cursor_type(Clutter.CursorType.INHERIT);
            this._overlay.destroy();
            this._overlay = null;
        }
        this._dims = null;
        this._border = null;
        this._label = null;
        this._model = null;
    }

    _monitors() {
        return Main.layoutManager.monitors;
    }

    _monitorAt(x, y) {
        const monitors = this._monitors();
        const index = monitorIndexAt(monitors, x, y);
        return {index, monitor: monitors[index]};
    }

    // ---------------------------------------------------------------- visuals

    _placeLabel(text, px, py, bounds) {
        const label = this._label;
        label.text = text;
        const [, w] = label.get_preferred_width(-1);
        const [, h] = label.get_preferred_height(w);
        const pos = labelPosition({px, py, labelWidth: w, labelHeight: h, bounds});
        label.set_position(pos.x, pos.y);
        label.show();
    }

    _updateCrosshair(px, py) {
        if (!this._overlay)
            return;
        const {monitor} = this._monitorAt(px, py);
        if (!monitor)
            return;
        for (const d of this._dims)
            d.hide();
        this._border.hide();
        const p = relativePoint(px, py, monitor, this._uiScale);
        this._placeLabel(crosshairLabel(p.x, p.y), px, py, monitor);
    }

    _updateDrag(px, py) {
        if (!this._overlay || !this._model)
            return;
        const bounds = this._dragMonitor;
        const rect = this._model.rect;
        const dims = dimRects(bounds, rect);
        for (let i = 0; i < 4; i++)
            setGeometry(this._dims[i], dims[i]);
        if (isEmptyRect(rect)) {
            this._border.hide();
        } else {
            // The border sits just outside the captured pixels.
            setGeometry(this._border, {
                x: rect.x - 1, y: rect.y - 1, width: rect.width + 2, height: rect.height + 2,
            });
        }
        const size = sizeInPoints(rect, this._uiScale);
        this._placeLabel(sizeLabel(size.width, size.height), px, py, bounds);
    }

    // ----------------------------------------------------------------- events

    _modifiersFrom(event) {
        const state = event.get_state();
        return {
            shift: (state & Clutter.ModifierType.SHIFT_MASK) !== 0,
            alt: (state & Clutter.ModifierType.MOD1_MASK) !== 0,
        };
    }

    _onPress(event) {
        if (event.get_button() !== Clutter.BUTTON_PRIMARY || this._state !== 'crosshair')
            return Clutter.EVENT_STOP;
        const [x, y] = event.get_coords();
        const {index, monitor} = this._monitorAt(x, y);
        if (!monitor)
            return Clutter.EVENT_STOP;
        const mods = this._modifiersFrom(event);
        this._shift = mods.shift;
        this._alt = mods.alt;
        this._dragMonitor = {x: monitor.x, y: monitor.y, width: monitor.width, height: monitor.height};
        this._dragMonitorIndex = index;
        this._model = new SelectionModel(this._dragMonitor, x, y);
        this._model.update({shift: this._shift, alt: this._alt, space: false});
        this._state = 'dragging';
        this._lastPointer = [x, y];
        this._updateDrag(x, y);
        return Clutter.EVENT_STOP;
    }

    _onMotion(event) {
        const [x, y] = event.get_coords();
        this._lastPointer = [x, y];
        if (this._state === 'crosshair') {
            this._updateCrosshair(x, y);
        } else if (this._state === 'dragging') {
            const mods = this._modifiersFrom(event);
            this._shift = mods.shift;
            this._alt = mods.alt;
            this._model.update({x, y, shift: this._shift, alt: this._alt, space: this._space});
            this._updateDrag(x, y);
        }
        return Clutter.EVENT_STOP;
    }

    _onRelease(event) {
        if (event.get_button() !== Clutter.BUTTON_PRIMARY || this._state !== 'dragging')
            return Clutter.EVENT_STOP;
        const [x, y] = event.get_coords();
        this._model.update({x, y, shift: this._shift, alt: this._alt, space: this._space});
        const rect = this._model.rect;
        if (this._model.isClick || isEmptyRect(rect)) {
            // A click or a zero-size rectangle: nothing captured, keep going.
            this._state = 'crosshair';
            this._model = null;
            this._space = false;
            this._updateCrosshair(x, y);
            return Clutter.EVENT_STOP;
        }
        this._state = 'capturing';
        this._capture(rect, this._dragMonitorIndex).catch(e =>
            logError(e, 'macshot: selection capture'));
        return Clutter.EVENT_STOP;
    }

    _refreshModel() {
        if (this._state !== 'dragging')
            return;
        this._model.update({shift: this._shift, alt: this._alt, space: this._space});
        const [x, y] = this._lastPointer ?? global.get_pointer();
        this._updateDrag(x, y);
    }

    _onKeyPress(event) {
        const sym = event.get_key_symbol();
        if (sym === Clutter.KEY_Escape) {
            this.close();
            return Clutter.EVENT_STOP;
        }
        if (sym === Clutter.KEY_space) {
            if (isRepeat(event) || this._space)
                return Clutter.EVENT_STOP;
            if (this._state === 'crosshair') {
                this._toWindowMode().catch(e => logError(e, 'macshot: window mode'));
            } else if (this._state === 'dragging') {
                this._space = true;
                this._refreshModel();
            }
            return Clutter.EVENT_STOP;
        }
        if (SHIFT_KEYS.has(sym)) {
            this._shift = true;
            this._refreshModel();
        } else if (ALT_KEYS.has(sym)) {
            this._alt = true;
            this._refreshModel();
        }
        return Clutter.EVENT_STOP;
    }

    _onKeyRelease(event) {
        const sym = event.get_key_symbol();
        if (sym === Clutter.KEY_space) {
            if (this._space) {
                this._space = false;
                this._refreshModel();
            }
        } else if (SHIFT_KEYS.has(sym)) {
            this._shift = false;
            this._refreshModel();
        } else if (ALT_KEYS.has(sym)) {
            this._alt = false;
            this._refreshModel();
        }
        return Clutter.EVENT_STOP;
    }

    // ----------------------------------------------------------------- actions

    async _capture(rect, monitorIndex) {
        // Hide the overlay and let one frame paint without it.
        this._overlay.hide();
        this._destroyOverlay();
        await waitForFrame(rect);
        try {
            await this._capturer.captureArea(rect.x, rect.y, rect.width, rect.height,
                {clipboard: this._clipboard, monitor: monitorIndex});
        } finally {
            this.close();
        }
    }

    async _toWindowMode() {
        const [px, py] = this._lastPointer ?? global.get_pointer();
        const {index} = this._monitorAt(px, py);
        // Keep the overlay (and its grab) while the module loads: the first
        // dynamic import reads the file asynchronously, and without a grab
        // keys and clicks would reach the windows below meanwhile. In state
        // 'window' the overlay ignores everything but Esc.
        this._state = 'window';

        let WindowPicker;
        try {
            ({WindowPicker} = await import('./windowPicker.js'));
        } catch (e) {
            logError(e, 'macshot: windowPicker.js unavailable, staying in selection mode');
        }
        if (this._closed)
            return;
        if (typeof WindowPicker !== 'function') {
            this._state = 'crosshair';
            return;
        }
        this._destroyOverlay();

        let done = false;
        const picker = new WindowPicker({
            settings: this._settings,
            capture: withClipboard(this._capturer, this._clipboard),
            clipboard: this._clipboard,
            onDone: result => {
                if (done)
                    return;
                done = true;
                if (this._picker === picker)
                    this._picker = null;
                if (this._closed)
                    return;
                if (result === 'selection') {
                    // Let the picker finish tearing down its grab first.
                    GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                        if (!this._closed && !this._openOverlay())
                            this.close();
                        return GLib.SOURCE_REMOVE;
                    });
                } else {
                    this.close();
                }
            },
        });
        this._picker = picker;
        try {
            picker.open(index);
        } catch (e) {
            logError(e, 'macshot: opening window picker');
            this._picker = null;
            done = true;
            if (!this._closed)
                this._openOverlay();
        }
    }
}
