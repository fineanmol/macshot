// Unit tests for extension/thumbnailPlacer.js pure helpers (owner B). Imported by run.js.
import {
    parseThumbnailTitle, isThumbnailWindow, thumbnailPosition, APP_ID, SHADOW_MARGIN,
} from '../../extension/thumbnailPlacer.js';

function eq(a, b, msg) {
    const sa = JSON.stringify(a), sb = JSON.stringify(b);
    if (sa !== sb)
        throw new Error(`${msg ?? 'not equal'}: ${sa} !== ${sb}`);
}

// eDP-1 1920x1200 at the left, DP-1 3440x1440 to the right, top bar 32 px on the primary.
const laptop = {x: 0, y: 32, width: 1920, height: 1168};
const wide = {x: 1920, y: 0, width: 3440, height: 1440};


/**
 * `tests` works with run.js's `Object.entries(tests)` (name → fn) and can also be iterated as
 * [{name, fn}].
 */
function asTests(list) {
    const obj = {};
    for (const {name, fn} of list)
        obj[name] = fn;
    Object.defineProperty(obj, Symbol.iterator, {value: () => list[Symbol.iterator]()});
    return obj;
}

export const tests = asTests([
    {name: 'thumbnailPlacer: parseThumbnailTitle', fn() {
        eq(parseThumbnailTitle('macshot-thumbnail-0'), 0);
        eq(parseThumbnailTitle('macshot-thumbnail-12'), 12);
        eq(parseThumbnailTitle('macshot-thumbnail-'), null);
        eq(parseThumbnailTitle('macshot-thumbnail-1a'), null);
        eq(parseThumbnailTitle('Markup — x.png'), null);
        eq(parseThumbnailTitle(null), null);
    }},
    {name: 'thumbnailPlacer: isThumbnailWindow matches app id + title', fn() {
        eq(isThumbnailWindow({wmClass: APP_ID, title: 'macshot-thumbnail-1'}), true);
        eq(isThumbnailWindow({wmClass: null, appId: APP_ID, title: 'macshot-thumbnail-1'}), true);
        eq(isThumbnailWindow({wmClass: 'other', title: 'macshot-thumbnail-1'}), false);
        eq(isThumbnailWindow({wmClass: APP_ID, title: 'Markup — a.png'}), false);
    }},
    {name: 'thumbnailPlacer: bottom-right with 16 px margin on each monitor (no shadow)', fn() {
        eq(thumbnailPosition({workArea: laptop, width: 240, height: 160, shadowMargin: 0}),
            {x: 1920 - 16 - 240, y: 32 + 1168 - 16 - 160});
        eq(thumbnailPosition({workArea: wide, width: 240, height: 160, shadowMargin: 0}),
            {x: 1920 + 3440 - 16 - 240, y: 1440 - 16 - 160});
    }},
    {name: 'thumbnailPlacer: shadow margin matches the app (14 px)', fn() {
        eq(SHADOW_MARGIN, 14);
    }},
    {name: 'thumbnailPlacer: visible card 16 px from the edges despite the shadow margin', fn() {
        // A 240x160 card in a (240+28)x(160+28) window.
        const m = SHADOW_MARGIN;
        const W = 240 + 2 * m, H = 160 + 2 * m;
        const p = thumbnailPosition({workArea: wide, width: W, height: H});
        eq(1920 + 3440 - (p.x + m + 240), 16, 'card right gap');
        eq(1440 - (p.y + m + 160), 16, 'card bottom gap');
        const q = thumbnailPosition({workArea: laptop, width: W, height: H});
        eq(1920 - (q.x + m + 240), 16, 'laptop card right gap');
        eq(32 + 1168 - (q.y + m + 160), 16, 'laptop card bottom gap');
        // Stacked: 16 px between the visible cards.
        const p1 = thumbnailPosition({workArea: wide, width: W, height: H, stackIndex: 1});
        eq((p.y + m) - (p1.y + m + 160), 16, 'gap between cards');
        const p2 = thumbnailPosition({workArea: wide, width: W, height: 100 + 2 * m,
            stackIndex: 2, lowerHeights: [H, H]});
        eq((p1.y + m) - (p2.y + m + 100), 16, 'gap above a second card');
        // The card (not the window) is kept inside the work area on the left/top.
        eq(thumbnailPosition({workArea: wide, width: W, height: H, stackIndex: 50}).y, -m);
    }},
    {name: 'thumbnailPlacer: stacks upward using the heights below', fn() {
        const base = {workArea: wide, width: 240, height: 160, shadowMargin: 0};
        const y0 = 1440 - 16 - 160;
        eq(thumbnailPosition({...base, stackIndex: 1}).y, y0 - 176);
        eq(thumbnailPosition({...base, stackIndex: 2}).y, y0 - 352);
        // A shorter thumbnail below (100 px) leaves less room.
        eq(thumbnailPosition({...base, stackIndex: 1, lowerHeights: [100]}).y, y0 - 116);
        // Never above/left of the work area.
        eq(thumbnailPosition({...base, stackIndex: 50}).y, 0);
        eq(thumbnailPosition({workArea: laptop, width: 5000, height: 100, shadowMargin: 0}).x, 0);
    }},
]);
