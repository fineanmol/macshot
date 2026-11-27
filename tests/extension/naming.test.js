import {eq, deepEq, throws} from './assert.js';
import {
    fileName, uniquePath, formatTimestamp, expandPath, normalizeExt,
    sanitizePrefix, splitExt, joinPath, displayOrder,
} from '../../extension/naming.js';

const D = new Date(2026, 10, 25, 10, 15, 30); // 25 Nov 2026 10:15:30 local
const AM = new Date(2026, 0, 5, 7, 3, 9);
const PM = new Date(2026, 0, 5, 23, 59, 59);

export const tests = {
    'timestamp is 24-hour, zero padded'() {
        eq(formatTimestamp(D), '2026-11-25 at 10.15.30');
        eq(formatTimestamp(AM), '2026-01-05 at 07.03.09');
        eq(formatTimestamp(PM), '2026-01-05 at 23.59.59');
    },
    'default name'() {
        eq(fileName({date: D}), 'Screenshot 2026-11-25 at 10.15.30.png');
    },
    'second display gets (2)'() {
        eq(fileName({date: D, index: 2}), 'Screenshot 2026-11-25 at 10.15.30 (2).png');
        eq(fileName({date: D, index: 1}), 'Screenshot 2026-11-25 at 10.15.30.png');
    },
    'prefix, no date, jpg'() {
        eq(fileName({prefix: 'Shot', includeDate: false, date: D, ext: 'jpg'}), 'Shot.jpg');
        eq(fileName({prefix: 'Screen Recording', date: D, ext: 'webm'}),
            'Screen Recording 2026-11-25 at 10.15.30.webm');
        eq(fileName({includeDate: false, index: 3}), 'Screenshot (3).png');
    },
    'prefix is sanitised'() {
        eq(sanitizePrefix('  a/b  '), 'a-b');
        eq(sanitizePrefix(''), 'Screenshot');
        eq(sanitizePrefix('   '), 'Screenshot');
        eq(sanitizePrefix(undefined), 'Screenshot');
    },
    'ext normalised'() {
        eq(normalizeExt('JPEG'), 'jpg');
        eq(normalizeExt('.png'), 'png');
        eq(normalizeExt(''), 'png');
        eq(normalizeExt(undefined), 'png');
    },
    'splitExt / joinPath'() {
        deepEq(splitExt('a b.png'), ['a b', '.png']);
        deepEq(splitExt('noext'), ['noext', '']);
        deepEq(splitExt('.hidden'), ['.hidden', '']);
        eq(joinPath('/d', 'f'), '/d/f');
        eq(joinPath('/d/', 'f'), '/d/f');
        eq(joinPath('/', 'f'), '/f');
    },
    'uniquePath without collision'() {
        eq(uniquePath('/d', 'S.png', () => false), '/d/S.png');
    },
    'uniquePath adds (2), (3)'() {
        const taken = new Set(['/d/S.png']);
        eq(uniquePath('/d', 'S.png', p => taken.has(p)), '/d/S (2).png');
        taken.add('/d/S (2).png');
        eq(uniquePath('/d', 'S.png', p => taken.has(p)), '/d/S (3).png');
    },
    'uniquePath continues an existing (n) suffix'() {
        const taken = new Set(['/d/S (2).png']);
        eq(uniquePath('/d', 'S (2).png', p => taken.has(p)), '/d/S (3).png');
    },
    'uniquePath for two quick ⌘⇧3 captures in the same second'() {
        const taken = new Set();
        const has = p => taken.has(p);
        const names = [];
        for (let shot = 0; shot < 2; shot++) {
            for (const index of [1, 2]) {
                const p = uniquePath('/d', fileName({date: D, index}), has);
                taken.add(p);
                names.push(p);
            }
        }
        eq(new Set(names).size, 4, 'all distinct');
        eq(names[0], '/d/Screenshot 2026-11-25 at 10.15.30.png');
        eq(names[1], '/d/Screenshot 2026-11-25 at 10.15.30 (2).png');
    },
    'uniquePath gives up eventually'() {
        throws(() => uniquePath('/d', 'S.png', () => true));
    },
    'expandPath'() {
        eq(expandPath('~/Desktop', '/home/u'), '/home/u/Desktop');
        eq(expandPath('~', '/home/u'), '/home/u');
        eq(expandPath('$HOME/Pictures/', '/home/u'), '/home/u/Pictures');
        eq(expandPath('/tmp/x//', '/home/u'), '/tmp/x');
        eq(expandPath('Shots', '/home/u'), '/home/u/Shots');
        eq(expandPath('', '/home/u'), '/home/u/Desktop');
        eq(expandPath('/', '/home/u'), '/');
    },
    'displayOrder puts the primary first'() {
        deepEq(displayOrder(2, 1), [1, 0]);
        deepEq(displayOrder(3, 0), [0, 1, 2]);
        deepEq(displayOrder(3, 2), [2, 0, 1]);
        deepEq(displayOrder(2, -1), [0, 1]);
        deepEq(displayOrder(0, 0), []);
    },
};
