import {eq, deepEq, ok} from './assert.js';
import {
    normalizeMode, isRecordMode, needsSelection, isScreenMode, actionLabel,
    handleCenters, hitTest, cursorForHit, resizeRect, moveRect, rectBetween,
    defaultSelection, decodeSelection, encodeSelection, initialSelection, sizeText,
    sizeLabelPosition, clampBox, toolbarPlacement, encodeToolbarPosition, menuPlacement,
    pointInRect, timerChoice, countdownSteps, collapseHome, expandHome, baseName, addRecent,
    saveToItems, applySaveTo, parseSources, microphoneItems, toRecorderRect,
} from '../../extension/toolbarMath.js';

const LAPTOP = {x: 0, y: 0, width: 1920, height: 1200};
const WIDE = {x: 1920, y: 0, width: 3440, height: 1440};
const MONS = [LAPTOP, WIDE];
const R = (x, y, width, height) => ({x, y, width, height});
const HOME = '/home/u';

export const tests = {
    'modes'() {
        eq(normalizeMode('record-screen'), 'record-screen');
        eq(normalizeMode('bogus'), 'capture-selection');
        ok(isRecordMode('record-selection') && !isRecordMode('capture-screen'));
        ok(needsSelection('capture-selection') && needsSelection('record-selection'));
        ok(!needsSelection('capture-window'));
        ok(isScreenMode('record-screen') && !isScreenMode('capture-window'));
        eq(actionLabel('record-screen'), 'Record');
        eq(actionLabel('capture-window'), 'Capture');
    },
    'handleCenters: 8 handles on corners and edge midpoints'() {
        const c = handleCenters(R(100, 100, 200, 100));
        deepEq(c.nw, {x: 100, y: 100});
        deepEq(c.n, {x: 200, y: 100});
        deepEq(c.se, {x: 300, y: 200});
        deepEq(c.w, {x: 100, y: 150});
        eq(Object.keys(c).length, 8);
    },
    'hitTest: handles, edges, inside, outside'() {
        const r = R(100, 100, 200, 100);
        eq(hitTest(r, 101, 99), 'nw');
        eq(hitTest(r, 300, 200), 'se');
        eq(hitTest(r, 200, 104), 'n');
        eq(hitTest(r, 150, 100), 'n', 'edge away from handle');
        eq(hitTest(r, 300, 130), 'e');
        eq(hitTest(r, 150, 150), 'move');
        eq(hitTest(r, 50, 50), null);
        eq(hitTest(r, 400, 150), null);
        eq(hitTest(null, 1, 1), null);
        eq(cursorForHit('ne'), 'NE_RESIZE');
        eq(cursorForHit('move'), 'MOVE');
        eq(cursorForHit(null), 'CROSSHAIR');
    },
    'resizeRect: each handle, flip, clamp, min size'() {
        const r = R(100, 100, 200, 100);
        deepEq(resizeRect(r, 'se', 10, 20, LAPTOP), R(100, 100, 210, 120));
        deepEq(resizeRect(r, 'nw', -10, -20, LAPTOP), R(90, 80, 210, 120));
        deepEq(resizeRect(r, 'n', 50, 30, LAPTOP), R(100, 130, 200, 70), 'n ignores dx');
        deepEq(resizeRect(r, 'w', 250, 0, LAPTOP), R(300, 100, 50, 100), 'w crosses e');
        deepEq(resizeRect(r, 'se', 5000, 5000, LAPTOP), R(100, 100, 1820, 1100), 'clamped');
        deepEq(resizeRect(r, 'e', -200, 0, LAPTOP), R(100, 100, 1, 100), 'min size');
        deepEq(resizeRect(R(1919, 0, 1, 10), 'w', 5, 0, LAPTOP), R(1919, 0, 1, 10));
    },
    'moveRect: keeps the whole rect inside'() {
        const r = R(100, 100, 200, 100);
        deepEq(moveRect(r, 50, 60, LAPTOP), R(150, 160, 200, 100));
        deepEq(moveRect(r, -500, -500, LAPTOP), R(0, 0, 200, 100));
        deepEq(moveRect(r, 5000, 5000, LAPTOP), R(1720, 1100, 200, 100));
        deepEq(moveRect(R(0, 0, 3000, 50), 0, 0, LAPTOP), R(0, 0, 1920, 50), 'shrinks to fit');
    },
    'rectBetween clamps to the display'() {
        deepEq(rectBetween(500, 500, 100, 50, LAPTOP), R(100, 50, 400, 450));
        deepEq(rectBetween(1800, 100, 2500, 300, LAPTOP), R(1800, 100, 120, 200));
    },
    'selection memory round trip'() {
        const r = R(2020, 50, 640, 480);
        const enc = encodeSelection(1, r, WIDE);
        deepEq(enc, [1, 100, 50, 640, 480]);
        deepEq(decodeSelection(enc, MONS), {monitorIndex: 1, rect: r});
        eq(decodeSelection([], MONS), null);
        eq(decodeSelection([2, 0, 0, 10, 10], MONS), null, 'display gone');
        eq(decodeSelection([0, 0, 0, 0, 10], MONS), null, 'empty');
        eq(decodeSelection([0, 1.5, 0, 10, 10], MONS), null, 'non-integer');
        deepEq(decodeSelection([0, 1800, 1100, 400, 300], MONS).rect, R(1520, 900, 400, 300),
            'moved inside when it no longer fits');
    },
    'initialSelection: remembered or default on pointer display'() {
        deepEq(initialSelection({saved: [1, 100, 50, 640, 480], remember: true, monitors: MONS,
            pointerMonitor: 0}), {monitorIndex: 1, rect: R(2020, 50, 640, 480)});
        deepEq(initialSelection({saved: [1, 100, 50, 640, 480], remember: false, monitors: MONS,
            pointerMonitor: 0}), {monitorIndex: 0, rect: R(480, 300, 960, 600)});
        deepEq(initialSelection({saved: [], remember: true, monitors: MONS, pointerMonitor: 1}),
            {monitorIndex: 1, rect: defaultSelection(WIDE)});
        deepEq(defaultSelection(WIDE), R(2780, 360, 1720, 720));
    },
    'size label'() {
        eq(sizeText(R(0, 0, 640.4, 480)), '640 × 480');
        deepEq(sizeLabelPosition(R(100, 100, 200, 100), 80, 20, LAPTOP), {x: 160, y: 208});
        deepEq(sizeLabelPosition(R(100, 1000, 200, 200), 80, 20, LAPTOP), {x: 160, y: 1172},
            'inside when no room below');
        deepEq(sizeLabelPosition(R(0, 100, 20, 100), 80, 20, LAPTOP), {x: 0, y: 208});
    },
    'toolbar placement: bottom centre, or remembered on the same display'() {
        deepEq(toolbarPlacement({monitor: LAPTOP, monitorIndex: 0, width: 600, height: 50,
            saved: []}), {x: 660, y: 1102});
        deepEq(toolbarPlacement({monitor: WIDE, monitorIndex: 1, width: 600, height: 50,
            saved: [1, 100, 200]}), {x: 2020, y: 200});
        deepEq(toolbarPlacement({monitor: LAPTOP, monitorIndex: 0, width: 600, height: 50,
            saved: [1, 100, 200]}), {x: 660, y: 1102}, 'other display: bottom centre');
        deepEq(toolbarPlacement({monitor: LAPTOP, monitorIndex: 0, width: 600, height: 50,
            saved: [0, 1800, 1190]}), {x: 1320, y: 1150}, 'clamped');
        deepEq(encodeToolbarPosition(1, 2020, 200, WIDE), [1, 100, 200]);
        deepEq(clampBox(-5, -5, 10, 10, LAPTOP), {x: 0, y: 0});
    },
    'menu placement: above, else below'() {
        deepEq(menuPlacement(R(500, 1100, 80, 40), 200, 300, LAPTOP), {x: 500, y: 792});
        deepEq(menuPlacement(R(500, 100, 80, 40), 200, 300, LAPTOP), {x: 500, y: 148});
        deepEq(menuPlacement(R(1850, 1100, 80, 40), 200, 300, LAPTOP), {x: 1720, y: 792});
        ok(pointInRect(5, 5, R(0, 0, 10, 10)) && !pointInRect(10, 5, R(0, 0, 10, 10)));
    },
    'timer'() {
        eq(timerChoice(0), 0);
        eq(timerChoice(5), 5);
        eq(timerChoice(9), 10);
        eq(timerChoice(2), 0);
        deepEq(countdownSteps(5), [5, 4, 3, 2, 1]);
        deepEq(countdownSteps(0), []);
    },
    'paths'() {
        eq(collapseHome('/home/u/Desktop', HOME), '~/Desktop');
        eq(collapseHome('/home/uu/x', HOME), '/home/uu/x');
        eq(collapseHome('/tmp/x/', HOME), '/tmp/x');
        eq(expandHome('~/Pictures', HOME), '/home/u/Pictures');
        eq(expandHome('~', HOME), HOME);
        eq(expandHome('/a/b/', HOME), '/a/b');
        eq(baseName('/a/b/Shots/'), 'Shots');
        deepEq(addRecent(['/a', '/b', '/c'], '/b'), ['/b', '/a', '/c']);
        deepEq(addRecent(['/a', '/b'], '/c/', 2), ['/c', '/a']);
    },
    'saveToItems: macOS order, exactly one checked'() {
        let items = saveToItems({saveTarget: 'file', location: '~/Desktop', recent: [], home: HOME});
        deepEq(items.map(i => i.label), ['Desktop', 'Documents', 'Clipboard', 'Preview',
            'Other Location…']);
        deepEq(items.filter(i => i.checked).map(i => i.id), ['desktop']);
        items = saveToItems({saveTarget: 'clipboard', location: '~/Desktop', recent: ['/x/Shots'],
            home: HOME});
        deepEq(items.filter(i => i.checked).map(i => i.id), ['clipboard']);
        ok(items.some(i => i.id === 'folder:/x/Shots' && i.label === 'Shots'));
        items = saveToItems({saveTarget: 'clipboard', location: '/srv/caps', recent: [],
            home: HOME});
        ok(items.some(i => i.id === 'folder:/srv/caps' && !i.checked),
            'current custom folder still listed (unchecked) while Clipboard is chosen');
        items = saveToItems({saveTarget: 'file', location: '/srv/caps', recent: ['/x/Shots'],
            home: HOME});
        deepEq(items.filter(i => i.checked).map(i => i.id), ['folder:/srv/caps'],
            'current folder listed even when not in recent');
        eq(items[items.length - 1].id, 'other');
        items = saveToItems({saveTarget: 'file', location: '~/Documents',
            recent: ['/home/u/Documents', '/x', '/x'], home: HOME});
        eq(items.filter(i => i.path === '/x').length, 1, 'no duplicates');
        eq(items.filter(i => i.path === '/home/u/Documents').length, 1);
    },
    'applySaveTo'() {
        deepEq(applySaveTo({id: 'clipboard'}, HOME), {saveTarget: 'clipboard'});
        deepEq(applySaveTo({id: 'desktop', path: '/home/u/Desktop'}, HOME),
            {saveTarget: 'file', location: '~/Desktop'});
        deepEq(applySaveTo({id: 'folder:/x', path: '/x'}, HOME), {saveTarget: 'file', location: '/x'});
        eq(applySaveTo({id: 'other'}, HOME), null);
    },
    'parseSources: inputs only'() {
        const json = JSON.stringify([
            {name: 'out.monitor', description: 'Monitor of X', monitor_source: 'out',
                properties: {'device.class': 'monitor'}},
            {name: 'alsa_input.mic', description: 'Built-in Mic', monitor_source: '',
                properties: {'device.class': 'sound'}},
            {name: 'usb.mono', description: '', monitor_source: ''},
        ]);
        deepEq(parseSources(json), [
            {name: 'alsa_input.mic', description: 'Built-in Mic'},
            {name: 'usb.mono', description: 'usb.mono'},
        ]);
        deepEq(parseSources('not json'), []);
        deepEq(parseSources('{}'), []);
    },
    'microphoneItems'() {
        const src = [{name: 'a', description: 'Mic A'}];
        deepEq(microphoneItems('', src).map(i => [i.label, i.checked]),
            [['None', true], ['Mic A', false]]);
        deepEq(microphoneItems('a', src).filter(i => i.checked).map(i => i.id), ['a']);
        deepEq(microphoneItems('gone', src).map(i => i.id), ['', 'a', 'gone'],
            'unplugged device stays listed');
    },
    'toRecorderRect'() {
        deepEq(toRecorderRect(R(1.2, 2, 3.6, 4)), {x: 1, y: 2, w: 4, h: 4});
    },
};
