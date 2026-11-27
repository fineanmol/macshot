// Pure rectangle maths for the ⌘⇧4 selection (no gi imports).
// Unit tested by tests/extension/selectionMath.test.js.
//
// All coordinates are logical stage coordinates (what Clutter events report).
// A "bounds" / "rect" is {x, y, width, height}.

const CLICK_SLOP = 2; // px of pointer travel that still counts as a click

/**
 * Clamps a point into bounds (edges inclusive).
 *
 * @param {number} x
 * @param {number} y
 * @param {object} b - bounds
 * @returns {{x: number, y: number}}
 */
export function clampPoint(x, y, b) {
    return {
        x: Math.min(Math.max(x, b.x), b.x + b.width),
        y: Math.min(Math.max(y, b.y), b.y + b.height),
    };
}

/**
 * Integer rectangle spanning two points. Edges are rounded independently so
 * a 0.4 px wobble doesn't change the size.
 *
 * @returns {{x: number, y: number, width: number, height: number}}
 */
export function rectFromPoints(ax, ay, bx, by) {
    const x1 = Math.round(Math.min(ax, bx));
    const x2 = Math.round(Math.max(ax, bx));
    const y1 = Math.round(Math.min(ay, by));
    const y2 = Math.round(Math.max(ay, by));
    return {x: x1, y: y1, width: x2 - x1, height: y2 - y1};
}

/**
 * Intersection of two rectangles; a rect of size 0 when they don't overlap.
 */
export function intersectRect(a, b) {
    const x1 = Math.max(a.x, b.x);
    const y1 = Math.max(a.y, b.y);
    const x2 = Math.min(a.x + a.width, b.x + b.width);
    const y2 = Math.min(a.y + a.height, b.y + b.height);
    return {x: x1, y: y1, width: Math.max(0, x2 - x1), height: Math.max(0, y2 - y1)};
}

/**
 * True when the rectangle has no area to capture.
 */
export function isEmptyRect(r) {
    return !r || r.width < 1 || r.height < 1;
}

/**
 * Index of the monitor containing the point; if none contains it (a gap in
 * the layout), the nearest one. -1 for an empty list.
 *
 * @param {object[]} monitors - [{x, y, width, height}, …]
 * @param {number} x
 * @param {number} y
 * @returns {number}
 */
export function monitorIndexAt(monitors, x, y) {
    let best = -1;
    let bestDist = Infinity;
    for (let i = 0; i < monitors.length; i++) {
        const m = monitors[i];
        if (x >= m.x && x < m.x + m.width && y >= m.y && y < m.y + m.height)
            return i;
        const c = clampPoint(x, y, m);
        const d = (c.x - x) ** 2 + (c.y - y) ** 2;
        if (d < bestDist) {
            bestDist = d;
            best = i;
        }
    }
    return best;
}

/**
 * The pointer position in points relative to the top-left of its display,
 * as the crosshair label shows it.
 *
 * @param {number} x - stage x
 * @param {number} y - stage y
 * @param {object} monitor - bounds of the display under the pointer
 * @param {number} [uiScale=1] - stage units per point (1 in logical layout)
 * @returns {{x: number, y: number}}
 */
export function relativePoint(x, y, monitor, uiScale = 1) {
    const s = uiScale > 0 ? uiScale : 1;
    return {
        x: Math.max(0, Math.floor((x - monitor.x) / s)),
        y: Math.max(0, Math.floor((y - monitor.y) / s)),
    };
}

/**
 * A rect's size in points.
 */
export function sizeInPoints(rect, uiScale = 1) {
    const s = uiScale > 0 ? uiScale : 1;
    return {width: Math.round(rect.width / s), height: Math.round(rect.height / s)};
}

/**
 * Label text. Crosshair mode shows the coordinates stacked (as macOS does),
 * drag mode shows `w × h`.
 */
export function crosshairLabel(px, py) {
    return `${px}\n${py}`;
}

export function sizeLabel(w, h) {
    return `${w} × ${h}`;
}

/**
 * Where to put the label: at the pointer's lower right, flipped to the left
 * and/or above when it would leave the display, and kept inside it.
 *
 * @param {object} p
 * @param {number} p.px - pointer x
 * @param {number} p.py - pointer y
 * @param {number} p.labelWidth
 * @param {number} p.labelHeight
 * @param {object} p.bounds - display bounds
 * @param {number} [p.offset=14]
 * @returns {{x: number, y: number}}
 */
export function labelPosition({px, py, labelWidth, labelHeight, bounds, offset = 14}) {
    let x = px + offset;
    let y = py + offset;
    if (x + labelWidth > bounds.x + bounds.width)
        x = px - offset - labelWidth;
    if (y + labelHeight > bounds.y + bounds.height)
        y = py - offset - labelHeight;
    x = Math.min(Math.max(x, bounds.x), bounds.x + bounds.width - labelWidth);
    y = Math.min(Math.max(y, bounds.y), bounds.y + bounds.height - labelHeight);
    return {x: Math.round(x), y: Math.round(y)};
}

/**
 * The four dimming rectangles around `hole` inside `bounds`
 * (top, bottom, left, right). Empty ones have zero size.
 */
export function dimRects(bounds, hole) {
    const h = intersectRect(hole, bounds);
    const bx2 = bounds.x + bounds.width;
    const by2 = bounds.y + bounds.height;
    return [
        {x: bounds.x, y: bounds.y, width: bounds.width, height: h.y - bounds.y},
        {x: bounds.x, y: h.y + h.height, width: bounds.width, height: by2 - (h.y + h.height)},
        {x: bounds.x, y: h.y, width: h.x - bounds.x, height: h.height},
        {x: h.x + h.width, y: h.y, width: bx2 - (h.x + h.width), height: h.height},
    ].map(r => ({...r, width: Math.max(0, r.width), height: Math.max(0, r.height)}));
}

/**
 * State of one drag. Feed every pointer motion and every modifier change to
 * update(); read rect.
 *
 * Behaviour (PLAN §1.2):
 * - plain: rect from the press point to the pointer;
 * - shift: lock one edge; the next movement picks the axis (horizontal →
 *   only width changes, vertical → only height); releasing unlocks;
 * - alt: symmetric about the press point;
 * - space (held): move the whole rect; releasing resumes resizing;
 * - any combination, switched in any order;
 * - always clamped to `bounds` (the display the drag started on).
 */
export class SelectionModel {
    /**
     * @param {object} bounds - display the drag started on
     * @param {number} x - press x
     * @param {number} y - press y
     */
    constructor(bounds, x, y) {
        this._bounds = {...bounds};
        const p = clampPoint(x, y, bounds);
        this._press = {x, y};
        this._anchor = {...p};
        this._pointer = {x, y};
        this._offset = {x: p.x - x, y: p.y - y};
        this._shift = false;
        this._shiftOrigin = null;
        this._axis = null;
        this._alt = false;
        this._space = false;
        this._moved = false;
        this._maxTravel = 0;
    }

    get bounds() {
        return {...this._bounds};
    }

    get anchor() {
        return {...this._anchor};
    }

    /** Axis chosen by Shift: null, 'x' (width changes) or 'y' (height changes). */
    get lockedAxis() {
        return this._shift ? this._axis : null;
    }

    get moving() {
        return this._space;
    }

    /** True while the gesture is still a click (no real drag, no move). */
    get isClick() {
        return !this._moved && this._maxTravel <= CLICK_SLOP;
    }

    _effective() {
        return {x: this._pointer.x + this._offset.x, y: this._pointer.y + this._offset.y};
    }

    /** The far corner after the Shift lock is applied, clamped to bounds. */
    _corner() {
        let c = this._effective();
        if (this._shift && this._shiftOrigin) {
            if (this._axis === 'x')
                c = {x: c.x, y: this._shiftOrigin.y};
            else if (this._axis === 'y')
                c = {x: this._shiftOrigin.x, y: c.y};
            else
                c = {...this._shiftOrigin};
        }
        return clampPoint(c.x, c.y, this._bounds);
    }

    /** The current selection, integer and inside bounds. */
    get rect() {
        const b = this._bounds;
        const a = this._anchor;
        const c = this._corner();
        if (this._alt) {
            const hx = Math.min(Math.abs(c.x - a.x), a.x - b.x, b.x + b.width - a.x);
            const hy = Math.min(Math.abs(c.y - a.y), a.y - b.y, b.y + b.height - a.y);
            return intersectRect(rectFromPoints(a.x - hx, a.y - hy, a.x + hx, a.y + hy), b);
        }
        return intersectRect(rectFromPoints(a.x, a.y, c.x, c.y), b);
    }

    /**
     * @param {object} input
     * @param {number} [input.x] - pointer x (omit for a modifier-only change)
     * @param {number} [input.y]
     * @param {boolean} [input.shift]
     * @param {boolean} [input.alt]
     * @param {boolean} [input.space]
     */
    update({x, y, shift, alt, space} = {}) {
        const nx = x ?? this._pointer.x;
        const ny = y ?? this._pointer.y;

        // Modifier transitions happen at the old pointer position.
        if (shift !== undefined && shift !== this._shift) {
            this._shift = shift;
            this._axis = null;
            this._shiftOrigin = shift ? this._corner() : null;
        }
        if (alt !== undefined)
            this._alt = alt;
        if (space !== undefined && space !== this._space) {
            this._space = space;
            if (space) {
                // Snap the effective pointer inside bounds so moves are exact.
                const e = this._effective();
                const c = clampPoint(e.x, e.y, this._bounds);
                this._offset = {x: c.x - this._pointer.x, y: c.y - this._pointer.y};
            }
        }

        const dx = nx - this._pointer.x;
        const dy = ny - this._pointer.y;
        this._maxTravel = Math.max(this._maxTravel,
            Math.abs(nx - this._press.x), Math.abs(ny - this._press.y));

        if (this._space && (dx !== 0 || dy !== 0)) {
            const r = this.rect;
            const b = this._bounds;
            const mx = Math.min(Math.max(dx, b.x - r.x), b.x + b.width - (r.x + r.width));
            const my = Math.min(Math.max(dy, b.y - r.y), b.y + b.height - (r.y + r.height));
            this._anchor = {x: this._anchor.x + mx, y: this._anchor.y + my};
            if (this._shiftOrigin)
                this._shiftOrigin = {x: this._shiftOrigin.x + mx, y: this._shiftOrigin.y + my};
            this._offset = {x: this._offset.x + mx - dx, y: this._offset.y + my - dy};
            if (mx !== 0 || my !== 0)
                this._moved = true;
        }

        this._pointer = {x: nx, y: ny};

        if (this._shift && this._axis === null && this._shiftOrigin && !this._space) {
            const e = this._effective();
            const ex = Math.abs(e.x - this._shiftOrigin.x);
            const ey = Math.abs(e.y - this._shiftOrigin.y);
            if (ex >= 1 || ey >= 1)
                this._axis = ex >= ey ? 'x' : 'y';
        }
        return this.rect;
    }
}
