// Pure helpers for the ⌘⇧5 toolbar (toolbar.js). No gi imports; unit tested by
// tests/extension/toolbarMath.test.js.
//
// Coordinates are logical stage coordinates. A "rect" / "bounds" is {x, y, width, height}.

export const MODES = [
    'capture-screen',
    'capture-window',
    'capture-selection',
    'record-screen',
    'record-selection',
];

export const DEFAULT_MODE = 'capture-selection';

/** A valid toolbar-mode value (unknown values fall back to capture-selection). */
export function normalizeMode(mode) {
    return MODES.includes(mode) ? mode : DEFAULT_MODE;
}

export function isRecordMode(mode) {
    return mode === 'record-screen' || mode === 'record-selection';
}

/** Modes that show the editable selection rectangle. */
export function needsSelection(mode) {
    return mode === 'capture-selection' || mode === 'record-selection';
}

/** Modes where the pointer becomes a camera and a click picks a display. */
export function isScreenMode(mode) {
    return mode === 'capture-screen' || mode === 'record-screen';
}

/** Label of the action button. */
export function actionLabel(mode) {
    return isRecordMode(mode) ? 'Record' : 'Capture';
}

// ------------------------------------------------------------------ selection rect

export const HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
export const MIN_SIZE = 1;

/** Centre of each of the 8 handles. */
export function handleCenters(r) {
    const x1 = r.x, y1 = r.y, x2 = r.x + r.width, y2 = r.y + r.height;
    const cx = r.x + r.width / 2, cy = r.y + r.height / 2;
    return {
        nw: {x: x1, y: y1}, n: {x: cx, y: y1}, ne: {x: x2, y: y1}, e: {x: x2, y: cy},
        se: {x: x2, y: y2}, s: {x: cx, y: y2}, sw: {x: x1, y: y2}, w: {x: x1, y: cy},
    };
}

/**
 * What a press at (x, y) grabs: a handle name, 'move' (inside the rect) or null (outside:
 * a new selection). Corners win over edges; handles win over the inside. `grab` is the
 * half-size of a handle's hit box. Edge handles only grab near their centre, like macOS;
 * the rest of an edge also resizes (so thin edges stay easy to grab).
 */
export function hitTest(r, x, y, grab = 8) {
    if (!r || r.width <= 0 || r.height <= 0)
        return null;
    const c = handleCenters(r);
    for (const h of ['nw', 'ne', 'se', 'sw', 'n', 'e', 's', 'w']) {
        if (Math.abs(x - c[h].x) <= grab && Math.abs(y - c[h].y) <= grab)
            return h;
    }
    const x2 = r.x + r.width, y2 = r.y + r.height;
    const edge = Math.min(grab / 2, 4);
    const inX = x >= r.x - edge && x <= x2 + edge;
    const inY = y >= r.y - edge && y <= y2 + edge;
    if (inY && Math.abs(x - r.x) <= edge)
        return 'w';
    if (inY && Math.abs(x - x2) <= edge)
        return 'e';
    if (inX && Math.abs(y - r.y) <= edge)
        return 'n';
    if (inX && Math.abs(y - y2) <= edge)
        return 's';
    if (x > r.x && x < x2 && y > r.y && y < y2)
        return 'move';
    return null;
}

const CURSORS = {
    nw: 'NW_RESIZE', n: 'N_RESIZE', ne: 'NE_RESIZE', e: 'E_RESIZE',
    se: 'SE_RESIZE', s: 'S_RESIZE', sw: 'SW_RESIZE', w: 'W_RESIZE', move: 'MOVE',
};

/** Clutter.CursorType member name for a hitTest() result; CROSSHAIR outside. */
export function cursorForHit(hit) {
    return CURSORS[hit] ?? 'CROSSHAIR';
}

function clamp(v, lo, hi) {
    return Math.min(Math.max(v, lo), hi);
}

/**
 * Resizes `start` by dragging `handle` by (dx, dy). Edges cross over (dragging the left edge
 * past the right one flips the rect, as on macOS and GNOME). Result is integer, at least
 * MIN_SIZE, inside `bounds`.
 */
export function resizeRect(start, handle, dx, dy, bounds) {
    let x1 = start.x, y1 = start.y;
    let x2 = start.x + start.width, y2 = start.y + start.height;
    if (handle.includes('w'))
        x1 += dx;
    if (handle.includes('e'))
        x2 += dx;
    if (handle.includes('n'))
        y1 += dy;
    if (handle.includes('s'))
        y2 += dy;
    const bx2 = bounds.x + bounds.width, by2 = bounds.y + bounds.height;
    let ax = Math.round(clamp(Math.min(x1, x2), bounds.x, bx2));
    let bx = Math.round(clamp(Math.max(x1, x2), bounds.x, bx2));
    let ay = Math.round(clamp(Math.min(y1, y2), bounds.y, by2));
    let by = Math.round(clamp(Math.max(y1, y2), bounds.y, by2));
    if (bx - ax < MIN_SIZE) {
        if (ax + MIN_SIZE <= bx2)
            bx = ax + MIN_SIZE;
        else
            ax = bx - MIN_SIZE;
    }
    if (by - ay < MIN_SIZE) {
        if (ay + MIN_SIZE <= by2)
            by = ay + MIN_SIZE;
        else
            ay = by - MIN_SIZE;
    }
    return {x: ax, y: ay, width: bx - ax, height: by - ay};
}

/** Moves `start` by (dx, dy), kept whole inside `bounds`. */
export function moveRect(start, dx, dy, bounds) {
    const w = Math.min(start.width, bounds.width);
    const h = Math.min(start.height, bounds.height);
    return {
        x: Math.round(clamp(start.x + dx, bounds.x, bounds.x + bounds.width - w)),
        y: Math.round(clamp(start.y + dy, bounds.y, bounds.y + bounds.height - h)),
        width: w,
        height: h,
    };
}

/** Rect spanning two points, clamped to bounds, integer. */
export function rectBetween(ax, ay, bx, by, bounds) {
    const c = (x, y) => ({
        x: clamp(x, bounds.x, bounds.x + bounds.width),
        y: clamp(y, bounds.y, bounds.y + bounds.height),
    });
    const p = c(ax, ay), q = c(bx, by);
    const x1 = Math.round(Math.min(p.x, q.x)), x2 = Math.round(Math.max(p.x, q.x));
    const y1 = Math.round(Math.min(p.y, q.y)), y2 = Math.round(Math.max(p.y, q.y));
    return {x: x1, y: y1, width: x2 - x1, height: y2 - y1};
}

/** The selection shown when there is no remembered one: centred, half the display. */
export function defaultSelection(m) {
    const width = Math.round(m.width / 2);
    const height = Math.round(m.height / 2);
    return {
        x: m.x + Math.round((m.width - width) / 2),
        y: m.y + Math.round((m.height - height) / 2),
        width, height,
    };
}

function isIntArray(a, n) {
    return Array.isArray(a) && a.length === n && a.every(v => Number.isInteger(v));
}

/**
 * The remembered selection (last-selection = [monitor, x, y, w, h], monitor-relative) as
 * {monitorIndex, rect} in stage coordinates, or null when it is missing, invalid, or its
 * display is gone. A rect that no longer fits (resolution changed) is shrunk/moved inside.
 */
export function decodeSelection(saved, monitors) {
    if (!isIntArray(saved, 5))
        return null;
    const [idx, rx, ry, w, h] = saved;
    const m = monitors[idx];
    if (!m || w < MIN_SIZE || h < MIN_SIZE)
        return null;
    const rect = moveRect({x: m.x + rx, y: m.y + ry, width: w, height: h}, 0, 0, m);
    return {monitorIndex: idx, rect};
}

/** last-selection value for a rect on monitors[monitorIndex]. */
export function encodeSelection(monitorIndex, rect, m) {
    return [monitorIndex, Math.round(rect.x - m.x), Math.round(rect.y - m.y),
        Math.round(rect.width), Math.round(rect.height)];
}

/**
 * The selection the toolbar starts with: the remembered one (when `remember` and it is
 * valid), else the default one on the pointer's display.
 */
export function initialSelection({saved, remember, monitors, pointerMonitor}) {
    if (remember) {
        const d = decodeSelection(saved, monitors);
        if (d)
            return d;
    }
    const idx = monitors[pointerMonitor] ? pointerMonitor : 0;
    return {monitorIndex: idx, rect: defaultSelection(monitors[idx])};
}

/** "w × h" label text. */
export function sizeText(rect) {
    return `${Math.round(rect.width)} × ${Math.round(rect.height)}`;
}

/**
 * Where the size label goes: centred below the rect, or inside its bottom edge when there
 * is no room below, always inside the display.
 */
export function sizeLabelPosition(rect, labelW, labelH, bounds, gap = 8) {
    let x = rect.x + (rect.width - labelW) / 2;
    let y = rect.y + rect.height + gap;
    if (y + labelH > bounds.y + bounds.height)
        y = rect.y + rect.height - gap - labelH;
    x = clamp(x, bounds.x, bounds.x + bounds.width - labelW);
    y = clamp(y, bounds.y, bounds.y + bounds.height - labelH);
    return {x: Math.round(x), y: Math.round(y)};
}

// ------------------------------------------------------------------ toolbar placement

export const BOTTOM_MARGIN = 48;

/** Keeps a w×h box inside bounds. */
export function clampBox(x, y, w, h, b) {
    return {
        x: Math.round(clamp(x, b.x, b.x + Math.max(0, b.width - w))),
        y: Math.round(clamp(y, b.y, b.y + Math.max(0, b.height - h))),
    };
}

/**
 * Where the toolbar opens: at its remembered spot when that was on this display
 * (toolbar-position = [monitor, x, y], monitor-relative), else bottom centre.
 */
export function toolbarPlacement({monitor, monitorIndex, width, height, saved,
    margin = BOTTOM_MARGIN}) {
    if (isIntArray(saved, 3) && saved[0] === monitorIndex)
        return clampBox(monitor.x + saved[1], monitor.y + saved[2], width, height, monitor);
    return clampBox(monitor.x + (monitor.width - width) / 2,
        monitor.y + monitor.height - margin - height, width, height, monitor);
}

/** toolbar-position value for the toolbar at stage (x, y) on monitors[monitorIndex]. */
export function encodeToolbarPosition(monitorIndex, x, y, m) {
    return [monitorIndex, Math.round(x - m.x), Math.round(y - m.y)];
}

/**
 * Where a popup menu of w×h goes for an anchor (the Options button) rect: above it,
 * left-aligned with it, or below when there is no room above; inside bounds.
 */
export function menuPlacement(anchor, w, h, bounds, gap = 8) {
    let y = anchor.y - gap - h;
    if (y < bounds.y)
        y = anchor.y + anchor.height + gap;
    return clampBox(anchor.x, y, w, h, bounds);
}

export function pointInRect(x, y, r) {
    return !!r && x >= r.x && y >= r.y && x < r.x + r.width && y < r.y + r.height;
}

// ------------------------------------------------------------------ timer

export const TIMER_CHOICES = [0, 5, 10];

/** The timer setting as one of the menu's choices (anything else rounds to the nearest). */
export function timerChoice(seconds) {
    const s = Number(seconds) || 0;
    let best = 0;
    for (const c of TIMER_CHOICES) {
        if (Math.abs(c - s) < Math.abs(best - s))
            best = c;
    }
    return best;
}

/** Numbers shown by the countdown, one per second: [5, 4, 3, 2, 1]. */
export function countdownSteps(seconds) {
    const n = Math.max(0, Math.floor(Number(seconds) || 0));
    return Array.from({length: n}, (_, i) => n - i);
}

// ------------------------------------------------------------------ save to / locations

/** Collapses the home folder to `~`. */
export function collapseHome(path, home) {
    const p = String(path ?? '').replace(/\/+$/, '');
    const h = String(home ?? '').replace(/\/+$/, '');
    if (h && (p === h || p.startsWith(`${h}/`)))
        return `~${p.slice(h.length)}`;
    return p;
}

/** Expands a leading `~`. */
export function expandHome(path, home) {
    const p = String(path ?? '');
    if (p === '~')
        return home;
    if (p.startsWith('~/'))
        return `${String(home).replace(/\/+$/, '')}/${p.slice(2)}`;
    return p.replace(/(.)\/+$/, '$1');
}

export function baseName(path) {
    const p = String(path ?? '').replace(/\/+$/, '');
    const i = p.lastIndexOf('/');
    return i >= 0 ? p.slice(i + 1) || '/' : p;
}

/** The recent-locations list with `path` added first, without duplicates, at most `max`. */
export function addRecent(list, path, max = 5) {
    const p = String(path ?? '').replace(/(.)\/+$/, '$1');
    if (!p)
        return [...(list ?? [])].slice(0, max);
    return [p, ...(list ?? []).filter(x => x.replace(/(.)\/+$/, '$1') !== p)].slice(0, max);
}

/**
 * The "Save to" section of the Options menu, macOS order: Desktop, Documents, Clipboard,
 * Preview, then the folders added via Other Location… (and the current location when it is
 * none of these), then Other Location…. Exactly one item is checked.
 *
 * @returns {Array<{id: string, label: string, checked: boolean, path?: string}>}
 */
export function saveToItems({saveTarget, location, recent = [], home}) {
    const loc = expandHome(location, home);
    const desktop = `${home}/Desktop`;
    const documents = `${home}/Documents`;
    const file = saveTarget !== 'clipboard' && saveTarget !== 'preview';
    const items = [
        {id: 'desktop', label: 'Desktop', path: desktop, checked: file && loc === desktop},
        {id: 'documents', label: 'Documents', path: documents, checked: file && loc === documents},
        {id: 'clipboard', label: 'Clipboard', checked: saveTarget === 'clipboard'},
        {id: 'preview', label: 'Preview', checked: saveTarget === 'preview'},
    ];
    const extra = recent.map(p => expandHome(p, home))
        .filter(p => p && p !== desktop && p !== documents);
    // The current folder stays listed while Clipboard/Preview is chosen, so it can be picked
    // again without "Other Location…".
    if (loc && loc !== desktop && loc !== documents && !extra.includes(loc))
        extra.unshift(loc);
    const seen = new Set();
    for (const p of extra) {
        if (seen.has(p))
            continue;
        seen.add(p);
        items.push({id: `folder:${p}`, label: baseName(p), path: p, checked: file && loc === p});
    }
    items.push({id: 'other', label: 'Other Location…', checked: false});
    return items;
}

/** What choosing a Save-to item writes: {saveTarget, location?}. */
export function applySaveTo(item, home) {
    if (item.id === 'clipboard' || item.id === 'preview')
        return {saveTarget: item.id};
    if (item.path)
        return {saveTarget: 'file', location: collapseHome(item.path, home)};
    return null;
}

// ------------------------------------------------------------------ microphones

/**
 * Input devices from `pactl -f json list sources`: every source that isn't the monitor of
 * an output. Returns [{name, description}].
 */
export function parseSources(jsonText) {
    let data;
    try {
        data = JSON.parse(jsonText);
    } catch {
        return [];
    }
    if (!Array.isArray(data))
        return [];
    return data.filter(s => s && typeof s.name === 'string' &&
        !s.monitor_source && !s.name.endsWith('.monitor') &&
        s.properties?.['device.class'] !== 'monitor')
        .map(s => ({name: s.name, description: s.description || s.name}));
}

/** The Microphone section: None, then each input; the current one checked. */
export function microphoneItems(current, sources) {
    const items = [{id: '', label: 'None', checked: !current}];
    for (const s of sources)
        items.push({id: s.name, label: s.description, checked: current === s.name});
    if (current && !sources.some(s => s.name === current))
        items.push({id: current, label: current, checked: true});
    return items;
}

/** recorder.js rect shape ({x, y, w, h}) from a {x, y, width, height} rect. */
export function toRecorderRect(r) {
    return {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)};
}
