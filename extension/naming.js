// Pure file-naming helpers (no gi imports, unit tested by tests/extension/naming.test.js).
//
//   fileName({prefix: 'Screenshot', includeDate: true, date, ext: 'png'})
//     -> 'Screenshot 2026-11-25 at 10.15.30.png'
//   fileName({..., index: 2})
//     -> 'Screenshot 2026-11-25 at 10.15.30 (2).png'
//   uniquePath('/home/u/Desktop', 'Screenshot … .png', exists)
//     -> first of 'Screenshot … .png', 'Screenshot … (2).png', … that `exists` rejects

const SUFFIX_RE = /^(.*) \((\d+)\)$/;

function pad2(n) {
    return String(n).padStart(2, '0');
}

/**
 * macOS-style timestamp in 24-hour local time: `2026-11-25 at 10.15.30`.
 *
 * @param {Date} date
 * @returns {string}
 */
export function formatTimestamp(date) {
    const d = `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
    const t = `${pad2(date.getHours())}.${pad2(date.getMinutes())}.${pad2(date.getSeconds())}`;
    return `${d} at ${t}`;
}

/**
 * Normalises an image type to a file extension.
 *
 * @param {string} ext - 'png', 'jpg', 'jpeg', '.png', …
 * @returns {string}
 */
export function normalizeExt(ext) {
    let e = String(ext ?? 'png').trim().toLowerCase().replace(/^\.+/, '');
    if (e === 'jpeg')
        e = 'jpg';
    return e || 'png';
}

/**
 * Makes a prefix safe as a file name component: no path separators or NULs,
 * no leading/trailing whitespace, never empty.
 *
 * @param {string} prefix
 * @returns {string}
 */
export function sanitizePrefix(prefix) {
    const p = String(prefix ?? '').replace(/[/\0]/g, '-').trim();
    return p || 'Screenshot';
}

/**
 * Builds a capture file name.
 *
 * @param {object} opts
 * @param {string} [opts.prefix='Screenshot']
 * @param {boolean} [opts.includeDate=true]
 * @param {Date} [opts.date=new Date()]
 * @param {string} [opts.ext='png']
 * @param {number} [opts.index=1] - 1-based display number; >1 adds ` (n)`
 * @returns {string}
 */
export function fileName({prefix = 'Screenshot', includeDate = true, date = new Date(),
    ext = 'png', index = 1} = {}) {
    let stem = sanitizePrefix(prefix);
    if (includeDate)
        stem += ` ${formatTimestamp(date)}`;
    if (Number.isInteger(index) && index > 1)
        stem += ` (${index})`;
    return `${stem}.${normalizeExt(ext)}`;
}

/**
 * Splits `name.ext` into [stem, '.ext']. A leading dot is part of the stem.
 *
 * @param {string} base
 * @returns {[string, string]}
 */
export function splitExt(base) {
    const dot = base.lastIndexOf('.');
    if (dot <= 0)
        return [base, ''];
    return [base.slice(0, dot), base.slice(dot)];
}

/**
 * Joins a directory and a file name with exactly one slash.
 *
 * @param {string} dir
 * @param {string} base
 * @returns {string}
 */
export function joinPath(dir, base) {
    if (!dir)
        return base;
    return dir.endsWith('/') ? `${dir}${base}` : `${dir}/${base}`;
}

/**
 * Returns `dir/base`, or on collision `dir/stem (n).ext` with the smallest
 * free n >= 2. A base that already ends in ` (k)` continues counting from
 * k + 1 instead of growing a second suffix.
 *
 * @param {string} dir
 * @param {string} base
 * @param {(path: string) => boolean} existsFn
 * @returns {string}
 */
export function uniquePath(dir, base, existsFn) {
    const first = joinPath(dir, base);
    if (!existsFn(first))
        return first;

    const [stem, ext] = splitExt(base);
    let root = stem;
    let n = 2;
    const m = SUFFIX_RE.exec(stem);
    if (m) {
        root = m[1];
        n = parseInt(m[2], 10) + 1;
    }
    for (let i = 0; i < 100000; i++, n++) {
        const candidate = joinPath(dir, `${root} (${n})${ext}`);
        if (!existsFn(candidate))
            return candidate;
    }
    throw new Error(`No free file name for ${first}`);
}

/**
 * Expands a leading `~` and `$HOME` in a settings path. Relative paths are
 * taken relative to home. Trailing slashes are removed (except for `/`).
 *
 * @param {string} path
 * @param {string} home
 * @returns {string}
 */
export function expandPath(path, home) {
    let p = String(path ?? '').trim();
    if (!p)
        p = '~/Desktop';
    if (p === '~' || p === '$HOME')
        p = home;
    else if (p.startsWith('~/'))
        p = joinPath(home, p.slice(2));
    else if (p.startsWith('$HOME/'))
        p = joinPath(home, p.slice(6));
    else if (!p.startsWith('/'))
        p = joinPath(home, p);
    while (p.length > 1 && p.endsWith('/'))
        p = p.slice(0, -1);
    return p;
}

/**
 * Order in which displays are numbered for ⌘⇧3: the primary display is
 * display 1, the others follow in monitor-index order.
 *
 * @param {number} count - number of monitors
 * @param {number} primaryIndex
 * @returns {number[]} monitor indices in display order
 */
export function displayOrder(count, primaryIndex) {
    const order = [];
    if (primaryIndex >= 0 && primaryIndex < count)
        order.push(primaryIndex);
    for (let i = 0; i < count; i++) {
        if (i !== primaryIndex)
            order.push(i);
    }
    return order;
}
