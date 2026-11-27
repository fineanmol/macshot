// Unit tests for extension/shadow.js pure helpers (owner B). Imported by run.js.
import GdkPixbuf from 'gi://GdkPixbuf';
import GLib from 'gi://GLib';

import {
    boxesForGauss, gaussianBlur, dilate, shadowPadding, frameCropInTexture, clearCornerShadow,
    composeShadow, encodePng, applyShadowToPng, addShadow, cleanCorners, DEFAULT_SHADOW,
} from '../../extension/shadow.js';

function assert(cond, msg) {
    if (!cond)
        throw new Error(msg ?? 'assertion failed');
}
function eq(a, b, msg) {
    const sa = JSON.stringify(a), sb = JSON.stringify(b);
    if (sa !== sb)
        throw new Error(`${msg ?? 'not equal'}: ${sa} !== ${sb}`);
}
function near(a, b, eps, msg) {
    if (Math.abs(a - b) > eps)
        throw new Error(`${msg ?? 'not near'}: ${a} vs ${b} (±${eps})`);
}

/** Opaque w×h image of one colour, optionally with transparent rounded-ish corners. */
function solid(w, h, [r, g, b, a] = [200, 100, 50, 255]) {
    const d = new Uint8Array(w * h * 4);
    for (let i = 0; i < w * h; i++)
        d.set([r, g, b, a], i * 4);
    return d;
}
const px = (d, w, x, y) => Array.from(d.subarray((y * w + x) * 4, (y * w + x) * 4 + 4));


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
    {name: 'shadow: padding matches macOS-like 56/36/76 at 1x and doubles at 2x', fn() {
        eq(shadowPadding(1), {left: 56, right: 56, top: 36, bottom: 76});
        eq(shadowPadding(2), {left: 112, right: 112, top: 72, bottom: 152});
    }},
    {name: 'shadow: boxesForGauss gives odd sizes approximating sigma', fn() {
        for (const sigma of [1, 3.3, 7, 20]) {
            const sizes = boxesForGauss(sigma, 3);
            eq(sizes.length, 3);
            sizes.forEach(s => assert(s % 2 === 1 && s >= 1, `odd size ${s}`));
            // Variance of n boxes of width w is sum((w^2-1)/12).
            const variance = sizes.reduce((acc, s) => acc + (s * s - 1) / 12, 0);
            near(Math.sqrt(variance), sigma, Math.max(0.6, sigma * 0.1), `sigma ${sigma}`);
        }
        eq(boxesForGauss(0, 3), [1, 1, 1]);
    }},
    {name: 'shadow: gaussianBlur preserves mass and spreads a point symmetrically', fn() {
        const w = 41, h = 41;
        const buf = new Float32Array(w * h);
        buf[20 * w + 20] = 1;
        gaussianBlur(buf, w, h, 3);
        const sum = buf.reduce((a, b) => a + b, 0);
        near(sum, 1, 1e-4, 'mass');
        near(buf[20 * w + 15], buf[20 * w + 25], 1e-6, 'symmetric x');
        near(buf[15 * w + 20], buf[25 * w + 20], 1e-6, 'symmetric y');
        assert(buf[20 * w + 20] > buf[20 * w + 23], 'peak at centre');
    }},
    {name: 'shadow: dilate grows a pixel to a square', fn() {
        const w = 7, h = 7;
        const buf = new Float32Array(w * h);
        buf[3 * w + 3] = 1;
        dilate(buf, w, h, 1);
        eq(Array.from(buf).reduce((a, b) => a + b, 0), 9);
        eq(buf[2 * w + 2], 1);
        eq(buf[1 * w + 1], 0);
    }},
    {name: 'shadow: frameCropInTexture removes CSD shadow margins at any scale', fn() {
        const frame = {x: 100, y: 50, width: 800, height: 600};
        const buffer = {x: 74, y: 30, width: 852, height: 650};
        eq(frameCropInTexture(frame, buffer, 1, 852, 650), [26, 20, 800, 600]);
        eq(frameCropInTexture(frame, buffer, 2, 1704, 1300), [52, 40, 1600, 1200]);
        eq(frameCropInTexture(frame, buffer, 1.25, 1065, 813), [33, 25, 1000, 750]);
        // SSD / no CSD: frame == buffer.
        eq(frameCropInTexture(frame, frame, 1, 800, 600), [0, 0, 800, 600]);
        // Clamped to the texture; degenerate falls back to whole texture.
        eq(frameCropInTexture({x: 0, y: 0, width: 900, height: 900}, {x: 0, y: 0, width: 800, height: 600}, 1, 800, 600), [0, 0, 800, 600]);
        eq(frameCropInTexture({x: 5000, y: 0, width: 10, height: 10}, {x: 0, y: 0, width: 800, height: 600}, 1, 800, 600), [0, 0, 800, 600]);
    }},
    {name: 'shadow: clearCornerShadow clears black low-alpha corner pixels only', fn() {
        const w = 10, h = 10;
        const d = solid(w, h);
        // Top-left corner: GTK shadow residue (black, alpha 40) and a transparent pixel.
        d.set([0, 0, 0, 40], 0);
        d.set([0, 0, 0, 0], 4);
        d.set([0, 0, 0, 30], w * 4);
        // Bottom-right: antialiased window edge (coloured, alpha 60) must stay.
        d.set([200, 100, 50, 60], ((h - 1) * w + (w - 1)) * 4);
        // An isolated black low-alpha pixel in the middle, unreachable: must stay.
        d.set([0, 0, 0, 20], (5 * w + 5) * 4);
        const n = clearCornerShadow(d, w, h, w * 4, 4);
        eq(n, 2, 'cleared count (alpha-0 pixel already clear)');
        eq(px(d, w, 0, 0), [0, 0, 0, 0]);
        eq(px(d, w, 0, 1), [0, 0, 0, 0]);
        eq(px(d, w, 9, 9), [200, 100, 50, 60]);
        eq(px(d, w, 5, 5), [0, 0, 0, 20]);
        eq(px(d, w, 2, 0), [200, 100, 50, 255]);
    }},
    {name: 'shadow: composeShadow keeps the window intact and pads the canvas', fn() {
        const w = 40, h = 30;
        const src = solid(w, h);
        const res = composeShadow(src, w, h, w * 4, 1);
        const pad = shadowPadding(1);
        eq([res.width, res.height], [w + pad.left + pad.right, h + pad.top + pad.bottom]);
        eq([res.x, res.y], [pad.left, pad.top]);
        // Opaque window pixels are copied exactly.
        for (const [x, y] of [[0, 0], [w - 1, h - 1], [17, 11]])
            eq(px(res.data, res.width, res.x + x, res.y + y), [200, 100, 50, 255], `window px ${x},${y}`);
    }},
    {name: 'shadow: shadow is black, soft, darker below than above, transparent at the edges', fn() {
        const w = 120, h = 80;
        const res = composeShadow(solid(w, h), w, h, w * 4, 1);
        const W = res.width;
        const alphaAt = (x, y) => px(res.data, W, x, y)[3];
        const cx = res.x + w / 2;
        const above = alphaAt(cx, res.y - 6);
        const below = alphaAt(cx, res.y + h + 6);
        assert(below > above, `below ${below} > above ${above}`);
        assert(below > 40, `visible shadow below (${below})`);
        assert(below <= Math.round(DEFAULT_SHADOW.opacity * 255) + 1, 'never above max opacity');
        eq(px(res.data, W, cx, res.y + h + 6).slice(0, 3), [0, 0, 0], 'black');
        // Corners of the canvas are (near) fully transparent.
        for (const [x, y] of [[0, 0], [W - 1, 0], [0, res.height - 1], [W - 1, res.height - 1]])
            assert(alphaAt(x, y) <= 2, `corner ${x},${y} alpha ${alphaAt(x, y)}`);
        // Left/right symmetric.
        near(alphaAt(res.x - 10, res.y + h / 2), alphaAt(res.x + w + 9, res.y + h / 2), 3, 'symmetric');
        // Monotonic fall-off away from the window, below it.
        let prev = 256;
        for (let dy = 4; dy < 70; dy += 6) {
            const a = alphaAt(cx, res.y + h + dy);
            assert(a <= prev, `fall-off at +${dy}: ${a} > ${prev}`);
            prev = a;
        }
    }},
    {name: 'shadow: semi-transparent window pixels composite over the shadow', fn() {
        const w = 60, h = 60;
        const src = solid(w, h);
        // Transparent rounded-corner pixel at the bottom-left of the window.
        src.set([0, 0, 0, 0], ((h - 1) * w) * 4);
        src.set([255, 255, 255, 128], ((h - 1) * w + 1) * 4);
        const res = composeShadow(src, w, h, w * 4, 1);
        const corner = px(res.data, res.width, res.x, res.y + h - 1);
        assert(corner[3] > 0 && corner[3] < 255, `corner shows shadow through (${corner})`);
        eq(corner.slice(0, 3), [0, 0, 0]);
        const half = px(res.data, res.width, res.x + 1, res.y + h - 1);
        assert(half[3] > 128, 'half-transparent pixel gains alpha from shadow');
        assert(half[0] < 255 && half[0] > 128, 'colour mixed toward black');
    }},
    {name: 'shadow: encodePng / applyShadowToPng round-trip through GdkPixbuf', fn() {
        const w = 20, h = 10;
        const png = encodePng(solid(w, h), w, h);
        eq(Array.from(png.subarray(0, 4)), [0x89, 0x50, 0x4e, 0x47], 'PNG magic');
        const load = bytes => {
            const l = new GdkPixbuf.PixbufLoader();
            l.write_bytes(new GLib.Bytes(bytes));
            l.close();
            return l.get_pixbuf();
        };
        const plain = load(applyShadowToPng(png, {shadow: false}));
        eq([plain.get_width(), plain.get_height(), plain.get_has_alpha()], [w, h, true]);
        const shadowed = load(applyShadowToPng(png, {shadow: true, scale: 1}));
        const pad = shadowPadding(1);
        eq([shadowed.get_width(), shadowed.get_height()], [w + pad.left + pad.right, h + pad.top + pad.bottom]);
    }},
    {name: 'shadow: addShadow/cleanCorners (capture.js hooks) take PNG bytes and a window', fn() {
        const w = 40, h = 20;
        const img = solid(w, h);
        img.set([0, 0, 0, 50], 0); // CSD shadow residue in the top-left corner
        const png = encodePng(img, w, h);
        const fakeWindow = {get_frame_rect: () => ({x: 0, y: 0, width: w / 2, height: h / 2})};
        const load = bytes => {
            const l = new GdkPixbuf.PixbufLoader();
            l.write_bytes(new GLib.Bytes(bytes));
            l.close();
            return l.get_pixbuf();
        };
        // 2x image (frame is half the pixel size): padding doubles.
        const out = load(addShadow(new GLib.Bytes(png), fakeWindow));
        const pad = shadowPadding(2);
        eq([out.get_width(), out.get_height()], [w + pad.left + pad.right, h + pad.top + pad.bottom]);
        const clean = load(cleanCorners(png, fakeWindow));
        eq([clean.get_width(), clean.get_height()], [w, h]);
        eq(Array.from(clean.read_pixel_bytes().toArray().subarray(0, 4)), [0, 0, 0, 0]);
    }},
    {name: 'shadow: composeShadow on a 1920x1200 window runs in reasonable time', fn() {
        const w = 1920, h = 1200;
        const t0 = Date.now();
        composeShadow(solid(w, h), w, h, w * 4, 1);
        const ms = Date.now() - t0;
        assert(ms < 3000, `took ${ms} ms`);
    }},
]);
