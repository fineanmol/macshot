// Unit tests for extension/windowPicker.js pure helpers (owner B). Imported by run.js.
import {
    rectContains, pickTopmost, isPickableWindow, readDisableShadow, wantsShadow,
} from '../../extension/windowPicker.js';

function eq(a, b, msg) {
    const sa = JSON.stringify(a), sb = JSON.stringify(b);
    if (sa !== sb)
        throw new Error(`${msg ?? 'not equal'}: ${sa} !== ${sb}`);
}

const win = over => ({
    typeName: 'NORMAL', minimized: false, visible: true, onActiveWorkspace: true,
    wmClass: 'org.gnome.Nautilus', title: 'Home', ...over,
});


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
    {name: 'windowPicker: rectContains is half-open and rejects empty rects', fn() {
        const r = {x: 10, y: 20, width: 100, height: 50};
        eq(rectContains(r, 10, 20), true);
        eq(rectContains(r, 109.9, 69.9), true);
        eq(rectContains(r, 110, 30), false);
        eq(rectContains(r, 50, 70), false);
        eq(rectContains({x: 0, y: 0, width: 0, height: 10}, 0, 0), false);
    }},
    {name: 'windowPicker: pickTopmost returns the first (topmost) hit across monitors', fn() {
        const targets = [
            {key: 'panel', rect: {x: 0, y: 0, width: 1920, height: 32}},
            {key: 'top', rect: {x: 100, y: 100, width: 300, height: 300}},
            {key: 'covered', rect: {x: 0, y: 0, width: 1000, height: 800}},
            {key: 'right', rect: {x: 1920, y: 0, width: 3440, height: 1440}},
        ];
        eq(pickTopmost(targets, 10, 10).key, 'panel');
        eq(pickTopmost(targets, 150, 150).key, 'top');
        eq(pickTopmost(targets, 600, 600).key, 'covered');
        eq(pickTopmost(targets, 2500, 600).key, 'right');
        eq(pickTopmost(targets, 1500, 1199), null);
    }},
    {name: 'windowPicker: isPickableWindow filters hidden, desktop and thumbnail windows', fn() {
        eq(isPickableWindow(win()), true);
        eq(isPickableWindow(win({typeName: 'DROPDOWN_MENU', title: ''})), true);
        eq(isPickableWindow(win({minimized: true})), false);
        eq(isPickableWindow(win({visible: false})), false);
        eq(isPickableWindow(win({onActiveWorkspace: false})), false);
        eq(isPickableWindow(win({typeName: 'DESKTOP'})), false);
        eq(isPickableWindow(win({wmClass: 'io.github.fineanmol.Macshot', title: 'macshot-thumbnail-3'})), false);
        eq(isPickableWindow(win({wmClass: 'io.github.fineanmol.Macshot', title: 'Markup — a.png'})), true);
    }},
    {name: 'windowPicker: readDisableShadow accepts Gio.Settings or typed wrappers', fn() {
        eq(readDisableShadow(null), false);
        eq(readDisableShadow({get_boolean: k => k === 'disable-shadow'}), true);
        eq(readDisableShadow({disableShadow: true}), true);
        eq(readDisableShadow({disableShadow() {
            return true;
        }}), true);
        eq(readDisableShadow({get: k => k === 'disable-shadow' ? false : null}), false);
        eq(readDisableShadow({}), false);
    }},
    {name: 'windowPicker: Alt or the setting disables the shadow', fn() {
        eq(wantsShadow(false, false), true);
        eq(wantsShadow(true, false), false);
        eq(wantsShadow(false, true), false);
        eq(wantsShadow(true, true), false);
    }},
]);
