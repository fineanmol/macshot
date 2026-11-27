// macshot: window images with a macOS-like drop shadow (PLAN §1.3).
//
// A window is rendered from its actor (so covering windows don't matter), cropped to its frame
// (dropping GTK's own client-side shadow), and composited onto a larger transparent canvas over a
// soft black shadow that is offset downward.
//
// Why not Cairo: gjs's cairo binding can't load pixels from memory or read them back
// (ImageSurface has no getData/createForData), and Cairo has no blur anyway. So the blur and the
// "over" compositing run in plain JS on the RGBA buffer (the blur on a downsampled mask, which is
// cheap and indistinguishable for a shadow this soft), and GdkPixbuf encodes the PNG.
//
// Everything above `renderWindowPng` is pure (no gi imports needed) and unit tested in
// tests/extension/shadow.test.js. GLib and GdkPixbuf import fine in plain gjs; Shell is loaded
// lazily so this module also imports outside gnome-shell.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GdkPixbuf from 'gi://GdkPixbuf';

// ---- Tunables (logical points; multiplied by the window's buffer scale) ----------------------
// Tune against a real Mac window screenshot. With these, the canvas grows 56 pt left/right,
// 36 pt on top and 76 pt below the window, like a macOS window capture.

/** Vertical shadow offset, positive = downward. */
export const SHADOW_OFFSET_Y = 20;
/** Gaussian standard deviation of the blur. */
export const SHADOW_SIGMA = 20;
/** Grow the window's silhouette by this much before blurring. */
export const SHADOW_SPREAD = 4;
/** Peak opacity of the shadow (0..1). */
export const SHADOW_OPACITY = 0.5;
/** Shadow colour, RGB 0..255. */
export const SHADOW_COLOR = [0, 0, 0];
/** How many sigmas of blur the canvas keeps (beyond that the shadow is invisible). */
export const SHADOW_EXTENT = 2.6;

/** Corner squares (pt) in which GTK's faint client-side shadow is cleared to transparency. */
export const CORNER_CLEAN_RADIUS = 16;
/** Pixels at or below this alpha (0..255) that are black count as leftover CSD shadow. */
export const CORNER_SHADOW_MAX_ALPHA = 96;
/** "Black" for the above: every channel (unpremultiplied) at or below this. */
export const CORNER_SHADOW_MAX_CHANNEL = 8;

export const DEFAULT_SHADOW = Object.freeze({
    offsetY: SHADOW_OFFSET_Y,
    sigma: SHADOW_SIGMA,
    spread: SHADOW_SPREAD,
    opacity: SHADOW_OPACITY,
    color: SHADOW_COLOR,
    extent: SHADOW_EXTENT,
});

// ---- Pure helpers ------------------------------------------------------------------------------

/**
 * Extra canvas on each side for a shadow at `scale` (texture px per logical pt).
 *
 * @param {number} scale
 * @param {object} [params]
 * @returns {{left: number, right: number, top: number, bottom: number}}
 */
export function shadowPadding(scale = 1, params = DEFAULT_SHADOW) {
    const ext = Math.ceil((params.spread + params.extent * params.sigma) * scale);
    const off = Math.round(params.offsetY * scale);
    return {
        left: ext,
        right: ext,
        top: Math.max(0, ext - off),
        bottom: Math.max(0, ext + off),
    };
}

/**
 * Box sizes (odd widths) whose successive application approximates a gaussian of `sigma`.
 * Classic "n box blurs" construction (W. Jarosz / I. Kutskir).
 *
 * @param {number} sigma
 * @param {number} n
 * @returns {number[]}
 */
export function boxesForGauss(sigma, n = 3) {
    if (!(sigma > 0))
        return new Array(n).fill(1);
    const wIdeal = Math.sqrt((12 * sigma * sigma / n) + 1);
    let wl = Math.floor(wIdeal);
    if (wl % 2 === 0)
        wl--;
    wl = Math.max(1, wl);
    const wu = wl + 2;
    const mIdeal = (12 * sigma * sigma - n * wl * wl - 4 * n * wl - 3 * n) / (-4 * wl - 4);
    const m = Math.round(mIdeal);
    const sizes = [];
    for (let i = 0; i < n; i++)
        sizes.push(i < m ? wl : wu);
    return sizes;
}

/** Horizontal box blur of radius r, zero outside the buffer. */
function boxBlurH(src, dst, w, h, r) {
    const inv = 1 / (2 * r + 1);
    for (let y = 0; y < h; y++) {
        const row = y * w;
        let acc = 0;
        for (let x = 0; x <= r && x < w; x++)
            acc += src[row + x];
        for (let x = 0; x < w; x++) {
            dst[row + x] = acc * inv;
            const add = x + r + 1;
            if (add < w)
                acc += src[row + add];
            const rem = x - r;
            if (rem >= 0)
                acc -= src[row + rem];
        }
    }
}

/** Vertical box blur of radius r, zero outside the buffer. */
function boxBlurV(src, dst, w, h, r) {
    const inv = 1 / (2 * r + 1);
    for (let x = 0; x < w; x++) {
        let acc = 0;
        for (let y = 0; y <= r && y < h; y++)
            acc += src[y * w + x];
        for (let y = 0; y < h; y++) {
            dst[y * w + x] = acc * inv;
            const add = y + r + 1;
            if (add < h)
                acc += src[add * w + x];
            const rem = y - r;
            if (rem >= 0)
                acc -= src[rem * w + x];
        }
    }
}

/**
 * In-place gaussian blur (3 box passes each way) of a single-channel float buffer.
 *
 * @param {Float32Array} buf
 * @param {number} w
 * @param {number} h
 * @param {number} sigma
 * @returns {Float32Array} buf
 */
export function gaussianBlur(buf, w, h, sigma) {
    if (!(sigma > 0) || w === 0 || h === 0)
        return buf;
    const tmp = new Float32Array(buf.length);
    for (const size of boxesForGauss(sigma, 3)) {
        const r = (size - 1) / 2;
        if (r <= 0)
            continue;
        boxBlurH(buf, tmp, w, h, r);
        boxBlurV(tmp, buf, w, h, r);
    }
    return buf;
}

/**
 * In-place separable max filter (dilation) of radius r.
 *
 * @param {Float32Array} buf
 * @param {number} w
 * @param {number} h
 * @param {number} r
 * @returns {Float32Array} buf
 */
export function dilate(buf, w, h, r) {
    if (r <= 0)
        return buf;
    const tmp = new Float32Array(buf.length);
    for (let y = 0; y < h; y++) {
        const row = y * w;
        for (let x = 0; x < w; x++) {
            let m = 0;
            const x0 = Math.max(0, x - r), x1 = Math.min(w - 1, x + r);
            for (let i = x0; i <= x1; i++) {
                if (buf[row + i] > m)
                    m = buf[row + i];
            }
            tmp[row + x] = m;
        }
    }
    for (let x = 0; x < w; x++) {
        for (let y = 0; y < h; y++) {
            let m = 0;
            const y0 = Math.max(0, y - r), y1 = Math.min(h - 1, y + r);
            for (let i = y0; i <= y1; i++) {
                if (tmp[i * w + x] > m)
                    m = tmp[i * w + x];
            }
            buf[y * w + x] = m;
        }
    }
    return buf;
}

/**
 * Where the window frame lies inside the actor's painted texture.
 *
 * @param {{x: number, y: number, width: number, height: number}} frame - frame rect (logical)
 * @param {{x: number, y: number, width: number, height: number}} buffer - buffer rect (logical)
 * @param {number} scale - texture px per logical px
 * @param {number} texWidth
 * @param {number} texHeight
 * @returns {number[]} [x, y, width, height] in texture pixels, clamped to the texture
 */
export function frameCropInTexture(frame, buffer, scale, texWidth, texHeight) {
    let x = Math.round((frame.x - buffer.x) * scale);
    let y = Math.round((frame.y - buffer.y) * scale);
    let x2 = Math.round((frame.x - buffer.x + frame.width) * scale);
    let y2 = Math.round((frame.y - buffer.y + frame.height) * scale);
    x = Math.min(Math.max(0, x), texWidth);
    y = Math.min(Math.max(0, y), texHeight);
    x2 = Math.min(Math.max(x, x2), texWidth);
    y2 = Math.min(Math.max(y, y2), texHeight);
    if (x2 - x <= 0 || y2 - y <= 0)
        return [0, 0, texWidth, texHeight];
    return [x, y, x2 - x, y2 - y];
}

/**
 * Clear GTK's faint client-side shadow that remains in the window's rounded corners after
 * cropping to the frame rect: in each corner square, transparent-ish black pixels connected to
 * the outermost corner pixel become fully transparent. Window content (non-black, or opaque)
 * stops the fill, so the rounded outline and its antialiasing stay.
 *
 * @param {Uint8Array} data - RGBA, unpremultiplied, modified in place
 * @param {number} w
 * @param {number} h
 * @param {number} stride - bytes per row
 * @param {number} radius - corner square size in pixels
 * @param {number} [maxAlpha]
 * @param {number} [maxChannel]
 * @returns {number} pixels cleared
 */
export function clearCornerShadow(data, w, h, stride, radius,
    maxAlpha = CORNER_SHADOW_MAX_ALPHA, maxChannel = CORNER_SHADOW_MAX_CHANNEL) {
    const R = Math.min(Math.ceil(radius), w, h);
    if (R <= 0)
        return 0;
    const isShadow = (x, y) => {
        const i = y * stride + x * 4;
        const a = data[i + 3];
        if (a === 0)
            return true;
        return a <= maxAlpha && data[i] <= maxChannel && data[i + 1] <= maxChannel &&
            data[i + 2] <= maxChannel;
    };
    let cleared = 0;
    const corners = [
        [0, 0, 1, 1], [w - 1, 0, -1, 1], [0, h - 1, 1, -1], [w - 1, h - 1, -1, -1],
    ];
    const seen = new Uint8Array(R * R);
    for (const [cx, cy, dx, dy] of corners) {
        seen.fill(0);
        if (!isShadow(cx, cy))
            continue;
        // Local coords (u, v) in 0..R-1, u along dx from cx.
        const stack = [0, 0];
        seen[0] = 1;
        while (stack.length) {
            const v = stack.pop();
            const u = stack.pop();
            const x = cx + u * dx, y = cy + v * dy;
            const i = y * stride + x * 4;
            if (data[i + 3] !== 0 || data[i] || data[i + 1] || data[i + 2]) {
                data[i] = data[i + 1] = data[i + 2] = data[i + 3] = 0;
                cleared++;
            }
            for (const [nu, nv] of [[u + 1, v], [u, v + 1], [u - 1, v], [u, v - 1]]) {
                if (nu < 0 || nv < 0 || nu >= R || nv >= R || seen[nv * R + nu])
                    continue;
                seen[nv * R + nu] = 1;
                if (isShadow(cx + nu * dx, cy + nv * dy))
                    stack.push(nu, nv);
            }
        }
    }
    return cleared;
}

/**
 * Composite an RGBA window image onto a padded transparent canvas over a soft drop shadow
 * derived from the window's own alpha (so rounded corners shape the shadow too).
 *
 * @param {Uint8Array} src - RGBA, unpremultiplied
 * @param {number} w
 * @param {number} h
 * @param {number} stride - bytes per source row
 * @param {number} scale - texture px per logical pt (shadow params are in pt)
 * @param {object} [params] - see DEFAULT_SHADOW
 * @returns {{data: Uint8Array, width: number, height: number, x: number, y: number}}
 *   x, y: where the window's top-left landed in the canvas
 */
export function composeShadow(src, w, h, stride, scale = 1, params = DEFAULT_SHADOW) {
    const pad = shadowPadding(scale, params);
    const W = w + pad.left + pad.right;
    const H = h + pad.top + pad.bottom;
    const out = new Uint8Array(W * H * 4);
    const [cr, cg, cb] = params.color;
    const opacity = Math.min(1, Math.max(0, params.opacity));

    // 1. Window alpha, shifted by the offset, averaged into a coarse grid (d×d px per cell).
    const sigmaPx = params.sigma * scale;
    const d = Math.max(1, Math.floor(sigmaPx / 3));
    const gw = Math.ceil(W / d) + 1;
    const gh = Math.ceil(H / d) + 1;
    const grid = new Float32Array(gw * gh);
    const offY = Math.round(params.offsetY * scale);
    const norm = 1 / (d * d * 255);
    for (let y = 0; y < h; y++) {
        const cy = y + pad.top + offY;
        if (cy < 0 || cy >= H)
            continue;
        const grow = Math.floor(cy / d) * gw;
        const srow = y * stride;
        for (let x = 0; x < w; x++) {
            const a = src[srow + x * 4 + 3];
            if (a)
                grid[grow + Math.floor((x + pad.left) / d)] += a * norm;
        }
    }

    // 2. Spread, then blur, in grid space.
    dilate(grid, gw, gh, Math.round(params.spread * scale / d));
    gaussianBlur(grid, gw, gh, sigmaPx / d);

    // 3. Upsample bilinearly and composite the window "over" the shadow.
    const gx0 = new Int32Array(W), gfx = new Float32Array(W);
    for (let X = 0; X < W; X++) {
        const g = Math.min(Math.max((X + 0.5) / d - 0.5, 0), gw - 1.001);
        gx0[X] = Math.floor(g);
        gfx[X] = g - gx0[X];
    }
    for (let Y = 0; Y < H; Y++) {
        const g = Math.min(Math.max((Y + 0.5) / d - 0.5, 0), gh - 1.001);
        const y0 = Math.floor(g), fy = g - y0;
        const r0 = y0 * gw, r1 = r0 + gw;
        const sy = Y - pad.top;
        const inRow = sy >= 0 && sy < h;
        const orow = Y * W * 4;
        for (let X = 0; X < W; X++) {
            const x0 = gx0[X], fx = gfx[X];
            const top = grid[r0 + x0] * (1 - fx) + grid[r0 + x0 + 1] * fx;
            const bot = grid[r1 + x0] * (1 - fx) + grid[r1 + x0 + 1] * fx;
            let sa = (top * (1 - fy) + bot * fy) * opacity;
            sa = sa < 0 ? 0 : sa > 1 ? 1 : sa;
            const o = orow + X * 4;
            const sx = X - pad.left;
            if (inRow && sx >= 0 && sx < w) {
                const i = sy * stride + sx * 4;
                const wa = src[i + 3] / 255;
                const oa = wa + sa * (1 - wa);
                if (oa > 0) {
                    const k = sa * (1 - wa);
                    out[o] = Math.round((src[i] * wa + cr * k) / oa);
                    out[o + 1] = Math.round((src[i + 1] * wa + cg * k) / oa);
                    out[o + 2] = Math.round((src[i + 2] * wa + cb * k) / oa);
                    out[o + 3] = Math.round(oa * 255);
                }
            } else if (sa > 0) {
                out[o] = cr;
                out[o + 1] = cg;
                out[o + 2] = cb;
                out[o + 3] = Math.round(sa * 255);
            }
        }
    }
    return {data: out, width: W, height: H, x: pad.left, y: pad.top};
}

// ---- GdkPixbuf glue (works in plain gjs) -----------------------------------------------------

/**
 * @param {Uint8Array} data - tightly packed RGBA
 * @param {number} width
 * @param {number} height
 * @returns {Uint8Array} PNG bytes
 */
export function encodePng(data, width, height) {
    const pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(new GLib.Bytes(data),
        GdkPixbuf.Colorspace.RGB, true, 8, width, height, width * 4);
    const [ok, png] = pixbuf.save_to_bufferv('png', [], []);
    if (!ok)
        throw new Error('macshot: PNG encoding failed');
    return png;
}

function pixbufRgba(pixbuf) {
    if (!pixbuf.get_has_alpha())
        pixbuf = pixbuf.add_alpha(false, 0, 0, 0);
    return {
        data: pixbuf.read_pixel_bytes().toArray(),
        width: pixbuf.get_width(),
        height: pixbuf.get_height(),
        stride: pixbuf.get_rowstride(),
    };
}

function packRgba({data, width, height, stride}) {
    if (stride === width * 4)
        return data.length === width * height * 4 ? data : data.slice(0, width * height * 4);
    const out = new Uint8Array(width * height * 4);
    for (let y = 0; y < height; y++)
        out.set(data.subarray(y * stride, y * stride + width * 4), y * width * 4);
    return out;
}

/**
 * Turn a window image (pixbuf) into the final PNG: corners cleaned, shadow optional.
 *
 * @param {GdkPixbuf.Pixbuf} pixbuf
 * @param {object} opts
 * @param {boolean} opts.shadow
 * @param {number} opts.scale - texture px per logical pt
 * @returns {Uint8Array} PNG bytes
 */
export function windowPixbufToPng(pixbuf, {shadow = true, scale = 1} = {}) {
    const img = pixbufRgba(pixbuf);
    const data = packRgba(img);
    const {width, height} = img;
    clearCornerShadow(data, width, height, width * 4, CORNER_CLEAN_RADIUS * scale);
    if (!shadow)
        return encodePng(data, width, height);
    const res = composeShadow(data, width, height, width * 4, scale);
    return encodePng(res.data, res.width, res.height);
}

/**
 * Add the shadow to an already-captured, tightly cropped window PNG (for example the output of
 * Shell.Screenshot.screenshot_window with include_frame). Prefer renderWindowPng, which also
 * handles covered and unfocused windows.
 *
 * @param {Uint8Array} pngBytes
 * @param {object} [opts]
 * @param {boolean} [opts.shadow]
 * @param {number} [opts.scale]
 * @returns {Uint8Array} PNG bytes
 */
export function applyShadowToPng(pngBytes, {shadow = true, scale = 1} = {}) {
    const loader = new GdkPixbuf.PixbufLoader();
    loader.write_bytes(new GLib.Bytes(pngBytes));
    loader.close();
    return windowPixbufToPng(loader.get_pixbuf(), {shadow, scale});
}

/**
 * capture.js hook: `Capturer.captureWindow` shoots the window tight to its frame, then calls
 * `addShadow(bytes, metaWindow)` when a shadow is wanted.
 *
 * @param {Uint8Array|GLib.Bytes} bytes - PNG of the window cropped to its frame
 * @param {Meta.Window} [metaWindow] - used to find the image scale (px per logical pt)
 * @returns {Uint8Array} PNG bytes with the shadow
 */
export function addShadow(bytes, metaWindow = null) {
    const png = bytes instanceof Uint8Array ? bytes : bytes.toArray();
    const loader = new GdkPixbuf.PixbufLoader();
    loader.write_bytes(new GLib.Bytes(png));
    loader.close();
    const pixbuf = loader.get_pixbuf();
    return windowPixbufToPng(pixbuf, {shadow: true, scale: imageScale(pixbuf, metaWindow)});
}

/**
 * capture.js hook for the shadow-free path (Alt+click / disable-shadow): clears GTK's faint
 * client-side shadow left in the rounded corners so they are clean transparency.
 *
 * @param {Uint8Array|GLib.Bytes} bytes - PNG of the window cropped to its frame
 * @param {Meta.Window} [metaWindow]
 * @returns {Uint8Array} PNG bytes
 */
export function cleanCorners(bytes, metaWindow = null) {
    const png = bytes instanceof Uint8Array ? bytes : bytes.toArray();
    const loader = new GdkPixbuf.PixbufLoader();
    loader.write_bytes(new GLib.Bytes(png));
    loader.close();
    const pixbuf = loader.get_pixbuf();
    return windowPixbufToPng(pixbuf, {shadow: false, scale: imageScale(pixbuf, metaWindow)});
}

/**
 * Image px per logical pt for a window image: from the frame width when the window is known,
 * else 1.
 *
 * @param {GdkPixbuf.Pixbuf} pixbuf
 * @param {Meta.Window|null} metaWindow
 * @returns {number}
 */
function imageScale(pixbuf, metaWindow) {
    try {
        const frame = metaWindow?.get_frame_rect();
        if (frame?.width > 0)
            return pixbuf.get_width() / frame.width;
        const s = metaWindow?.get_compositor_private()?.get_resource_scale();
        if (s > 0)
            return s;
    } catch {}
    return 1;
}

// ---- Shell side ----------------------------------------------------------------------------

let _Shell = null;
async function shell() {
    if (!_Shell) {
        _Shell = (await import('gi://Shell')).default;
        Gio._promisify(_Shell.Screenshot, 'composite_to_stream');
    }
    return _Shell;
}

/**
 * Render a window to a PNG, complete even when other windows cover it (paints the window actor
 * itself, like GNOME's own screenshot-window keybinding), cropped to the frame, with or without
 * the macOS-like shadow. Must run inside gnome-shell.
 *
 * capture.js's Capturer.captureWindow(metaWindow, {clipboard, shadow, monitor}) is expected to be
 * `deliver(await renderWindowPng(metaWindow, {shadow}), {clipboard, monitor})`.
 *
 * @param {Meta.Window} metaWindow
 * @param {object} [opts]
 * @param {boolean} [opts.shadow] - false: tight image, rounded corners kept as transparency
 * @returns {Promise<Uint8Array>} PNG bytes
 */
export async function renderWindowPng(metaWindow, {shadow = true} = {}) {
    const Shell = await shell();
    const actor = metaWindow.get_compositor_private();
    if (!actor)
        throw new Error('macshot: window has no actor');
    const frame = metaWindow.get_frame_rect();
    const buffer = metaWindow.get_buffer_rect();
    const content = actor.paint_to_content(null);
    if (!content)
        throw new Error('macshot: could not paint the window');
    const texture = content.get_texture();
    const tw = texture.get_width();
    const th = texture.get_height();
    const scale = buffer.width > 0 ? tw / buffer.width : actor.get_resource_scale();
    const [x, y, w, h] = frameCropInTexture(frame, buffer, scale, tw, th);

    const stream = Gio.MemoryOutputStream.new_resizable();
    const pixbuf = await Shell.Screenshot.composite_to_stream(
        texture, x, y, w, h, scale, null, 0, 0, 1, stream);
    stream.close(null);
    return windowPixbufToPng(pixbuf, {shadow, scale});
}
