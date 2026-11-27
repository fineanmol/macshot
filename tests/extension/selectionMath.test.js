import {eq, deepEq, ok} from './assert.js';
import {
    SelectionModel, clampPoint, rectFromPoints, intersectRect, isEmptyRect,
    monitorIndexAt, relativePoint, sizeInPoints, labelPosition, dimRects,
    crosshairLabel, sizeLabel,
} from '../../extension/selectionMath.js';

// eDP-1 1920×1200 on the left, DP-1 3440×1440 on the right (this machine).
const LAPTOP = {x: 0, y: 0, width: 1920, height: 1200};
const WIDE = {x: 1920, y: 0, width: 3440, height: 1440};
const MONS = [LAPTOP, WIDE];
const R = (x, y, width, height) => ({x, y, width, height});

export const tests = {
    'clampPoint'() {
        deepEq(clampPoint(-5, 50, LAPTOP), {x: 0, y: 50});
        deepEq(clampPoint(5000, 5000, LAPTOP), {x: 1920, y: 1200});
    },
    'rectFromPoints normalises direction and rounds'() {
        deepEq(rectFromPoints(10, 20, 5, 2), R(5, 2, 5, 18));
        deepEq(rectFromPoints(0.4, 0.6, 10.4, 10.6), R(0, 1, 10, 10));
    },
    'intersectRect / isEmptyRect'() {
        deepEq(intersectRect(R(0, 0, 10, 10), R(5, 5, 10, 10)), R(5, 5, 5, 5));
        deepEq(intersectRect(R(0, 0, 10, 10), R(20, 20, 5, 5)).width, 0);
        ok(isEmptyRect(R(0, 0, 0, 5)));
        ok(isEmptyRect(null));
        ok(!isEmptyRect(R(0, 0, 1, 1)));
    },
    'monitorIndexAt'() {
        eq(monitorIndexAt(MONS, 100, 100), 0);
        eq(monitorIndexAt(MONS, 1920, 100), 1);
        eq(monitorIndexAt(MONS, 1919, 100), 0);
        eq(monitorIndexAt(MONS, 100, 1300), 0, 'below laptop → nearest');
        eq(monitorIndexAt(MONS, 2000, 1430), 1);
        eq(monitorIndexAt([], 0, 0), -1);
    },
    'relativePoint is per display, in points'() {
        deepEq(relativePoint(2020, 50, WIDE), {x: 100, y: 50});
        deepEq(relativePoint(200, 100, LAPTOP, 2), {x: 100, y: 50});
        deepEq(sizeInPoints(R(0, 0, 200, 100), 2), {width: 100, height: 50});
    },
    'labels'() {
        eq(crosshairLabel(12, 34), '12\n34');
        eq(sizeLabel(640, 480), '640 × 480');
    },
    'labelPosition: lower right, flips at edges'() {
        deepEq(labelPosition({px: 100, py: 100, labelWidth: 50, labelHeight: 20, bounds: LAPTOP}),
            {x: 114, y: 114});
        deepEq(labelPosition({px: 1910, py: 1195, labelWidth: 50, labelHeight: 20, bounds: LAPTOP}),
            {x: 1846, y: 1161});
        const p = labelPosition({px: 1925, py: 5, labelWidth: 50, labelHeight: 20, bounds: WIDE});
        eq(p.x, 1939);
    },
    'dimRects surround the hole'() {
        const d = dimRects(R(0, 0, 100, 100), R(10, 20, 30, 40));
        deepEq(d[0], R(0, 0, 100, 20));
        deepEq(d[1], R(0, 60, 100, 40));
        deepEq(d[2], R(0, 20, 10, 40));
        deepEq(d[3], R(40, 20, 60, 40));
        const total = d.reduce((s, r) => s + r.width * r.height, 0);
        eq(total, 100 * 100 - 30 * 40);
    },
    'plain drag in any direction'() {
        const m = new SelectionModel(LAPTOP, 100, 100);
        deepEq(m.update({x: 300, y: 250}), R(100, 100, 200, 150));
        deepEq(m.update({x: 50, y: 20}), R(50, 20, 50, 80));
        ok(!m.isClick);
    },
    'click without drag is a click with an empty rect'() {
        const m = new SelectionModel(LAPTOP, 100, 100);
        m.update({x: 101, y: 100});
        ok(m.isClick);
        const m2 = new SelectionModel(LAPTOP, 100, 100);
        ok(isEmptyRect(m2.rect));
        ok(m2.isClick);
    },
    'clamped to the starting display'() {
        const m = new SelectionModel(LAPTOP, 1800, 100);
        deepEq(m.update({x: 2500, y: 300}), R(1800, 100, 120, 200), 'wanders right');
        deepEq(m.update({x: 1700, y: -50}), R(1700, 0, 100, 100), 'top edge');
        const w = new SelectionModel(WIDE, 2000, 100);
        deepEq(w.update({x: 1000, y: 1600}), R(1920, 100, 80, 1340), 'wanders left/down');
    },
    'alt: symmetric about the press point'() {
        const m = new SelectionModel(LAPTOP, 500, 500);
        m.update({alt: true});
        deepEq(m.update({x: 600, y: 550}), R(400, 450, 200, 100));
        deepEq(m.update({x: 450, y: 420}), R(450, 420, 100, 160));
        m.update({alt: false});
        deepEq(m.rect, R(450, 420, 50, 80), 'release alt → corner drag again');
    },
    'alt stays symmetric near the display edge'() {
        const m = new SelectionModel(LAPTOP, 50, 500);
        m.update({x: 200, y: 600, alt: true});
        deepEq(m.rect, R(0, 400, 100, 200));
    },
    'shift: horizontal movement changes only the width'() {
        const m = new SelectionModel(LAPTOP, 100, 100);
        m.update({x: 300, y: 200});
        m.update({shift: true});
        deepEq(m.update({x: 340, y: 205}), R(100, 100, 240, 100));
        eq(m.lockedAxis, 'x');
        deepEq(m.update({x: 360, y: 400}), R(100, 100, 260, 100), 'height stays locked');
        m.update({shift: false});
        deepEq(m.rect, R(100, 100, 260, 300), 'unlock follows pointer');
    },
    'shift: vertical movement changes only the height'() {
        const m = new SelectionModel(LAPTOP, 100, 100);
        m.update({x: 300, y: 200});
        m.update({shift: true});
        deepEq(m.rect, R(100, 100, 200, 100), 'no change before movement');
        eq(m.lockedAxis, null);
        deepEq(m.update({x: 302, y: 260}), R(100, 100, 200, 160));
        eq(m.lockedAxis, 'y');
        deepEq(m.update({x: 900, y: 280}), R(100, 100, 200, 180));
    },
    'shift re-pressed picks a new axis'() {
        const m = new SelectionModel(LAPTOP, 100, 100);
        m.update({x: 300, y: 200});
        m.update({shift: true});
        m.update({x: 350, y: 200});
        eq(m.lockedAxis, 'x');
        m.update({shift: false});
        m.update({shift: true});
        m.update({x: 350, y: 260});
        eq(m.lockedAxis, 'y');
        deepEq(m.rect, R(100, 100, 250, 160));
    },
    'shift + alt: locked axis, symmetric'() {
        const m = new SelectionModel(LAPTOP, 500, 500);
        m.update({x: 600, y: 560});
        m.update({shift: true, alt: true});
        deepEq(m.rect, R(400, 440, 200, 120));
        deepEq(m.update({x: 650, y: 570}), R(350, 440, 300, 120));
    },
    'space moves the rectangle without resizing'() {
        const m = new SelectionModel(LAPTOP, 100, 100);
        m.update({x: 300, y: 200});
        m.update({space: true});
        deepEq(m.update({x: 350, y: 260}), R(150, 160, 200, 100));
        m.update({space: false});
        deepEq(m.update({x: 400, y: 300}), R(150, 160, 250, 140), 'resizing resumes');
    },
    'space move is clamped to the display'() {
        const m = new SelectionModel(LAPTOP, 100, 100);
        m.update({x: 300, y: 200});
        m.update({space: true});
        deepEq(m.update({x: 2000, y: 200}), R(1720, 100, 200, 100));
        deepEq(m.update({x: 1900, y: 200}), R(1620, 100, 200, 100), 'moves back immediately');
        m.update({space: false});
        deepEq(m.update({x: 1910, y: 210}), R(1620, 100, 210, 110));
    },
    'space move then shift, any order'() {
        const m = new SelectionModel(LAPTOP, 100, 100);
        m.update({x: 300, y: 200});
        m.update({space: true});
        m.update({shift: true});
        deepEq(m.update({x: 320, y: 230}), R(120, 130, 200, 100));
        m.update({space: false});
        deepEq(m.update({x: 380, y: 235}), R(120, 130, 260, 100), 'axis x after move');
    },
    'space with alt moves the centre'() {
        const m = new SelectionModel(LAPTOP, 500, 500);
        m.update({x: 600, y: 600, alt: true});
        m.update({space: true});
        deepEq(m.update({x: 650, y: 610}), R(450, 410, 200, 200));
    },
    'moving makes it not a click'() {
        const m = new SelectionModel(LAPTOP, 100, 100);
        m.update({x: 102, y: 102});
        ok(m.isClick);
        m.update({x: 150, y: 150});
        ok(!m.isClick);
    },
};
