// gjs unit-test runner for the extension's pure modules.
//
//   gjs -m tests/extension/run.js            # run every tests/extension/*.test.js
//   gjs -m tests/extension/run.js naming     # only files whose name contains "naming"
//
// A test file exports `tests`: either an object mapping test names to
// functions, or an array of {name, fn}. Tests may be async and fail by
// throwing. Helpers are exported from
// tests/extension/assert.js. Exits non-zero when anything fails.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import System from 'system';

const here = GLib.path_get_dirname(GLib.filename_from_uri(import.meta.url)[0]);

function listTestFiles(filter) {
    const dir = Gio.File.new_for_path(here);
    const files = [];
    const en = dir.enumerate_children('standard::name,standard::type',
        Gio.FileQueryInfoFlags.NONE, null);
    let info;
    while ((info = en.next_file(null)) !== null) {
        const name = info.get_name();
        if (info.get_file_type() === Gio.FileType.REGULAR && name.endsWith('.test.js') &&
            (!filter.length || filter.some(f => name.includes(f))))
            files.push(name);
    }
    en.close(null);
    return files.sort();
}

let passed = 0;
let failed = 0;
const failures = [];

for (const name of listTestFiles(ARGV)) {
    let mod;
    try {
        mod = await import(`./${name}`);
    } catch (e) {
        failed++;
        failures.push(`${name}: failed to load: ${e}\n${e.stack ?? ''}`);
        print(`FAIL ${name} (load error)`);
        continue;
    }
    const tests = mod.tests ?? mod.default ?? {};
    const entries = Array.isArray(tests)
        ? tests.map((t, i) => [t.name ?? `#${i + 1}`, t.fn ?? t.test ?? t.run])
        : Object.entries(tests);
    for (const [tname, fn] of entries) {
        try {
            if (typeof fn !== 'function')
                throw new Error('test has no function');
            await fn();
            passed++;
            print(`ok   ${name} › ${tname}`);
        } catch (e) {
            failed++;
            failures.push(`${name} › ${tname}: ${e.message}\n${e.stack ?? ''}`);
            print(`FAIL ${name} › ${tname}`);
        }
    }
}

for (const f of failures)
    printerr(`\n${f}`);
print(`\n${passed} passed, ${failed} failed`);
System.exit(failed || passed === 0 ? 1 : 0);
