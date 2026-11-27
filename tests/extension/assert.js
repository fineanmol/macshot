// Tiny assertion helpers for tests/extension/*.test.js.

function fmt(v) {
    try {
        return JSON.stringify(v);
    } catch {
        return String(v);
    }
}

export function eq(actual, expected, msg = '') {
    if (actual !== expected)
        throw new Error(`${msg} expected ${fmt(expected)}, got ${fmt(actual)}`);
}

export function deepEq(actual, expected, msg = '') {
    if (fmt(actual) !== fmt(expected))
        throw new Error(`${msg} expected ${fmt(expected)}, got ${fmt(actual)}`);
}

export function ok(cond, msg = 'assertion failed') {
    if (!cond)
        throw new Error(msg);
}

export function throws(fn, msg = 'expected an exception') {
    try {
        fn();
    } catch {
        return;
    }
    throw new Error(msg);
}
