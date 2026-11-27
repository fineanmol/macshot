// Typed getters over the extension's GSettings (org.gnome.shell.extensions.macshot).
//
// Usage: `const s = new MacshotSettings(extension.getSettings())`, then
// `s.location`, `s.showThumbnail`, … Raw Gio.Settings is `s.gsettings`; the
// common Gio.Settings methods (get_boolean, connect, …) are forwarded too, so
// code that expects a plain Gio.Settings also works with this object.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {expandPath, normalizeExt, sanitizePrefix} from './naming.js';

export const KEYBINDING_KEYS = [
    'capture-screen',
    'capture-screen-clipboard',
    'capture-selection',
    'capture-selection-clipboard',
    'show-toolbar',
    // Bound by recorder.js only while a recording runs.
    'stop-recording',
];

export class MacshotSettings {
    /**
     * @param {Gio.Settings} gsettings
     */
    constructor(gsettings) {
        this.gsettings = gsettings;
    }

    /** Save folder, `~` expanded, absolute, no trailing slash. */
    get location() {
        return expandPath(this.gsettings.get_string('location'), GLib.get_home_dir());
    }

    /**
     * The save folder, created if missing. Falls back to the home folder
     * when it can't be created.
     *
     * @returns {string}
     */
    ensureLocation() {
        const dir = this.location;
        try {
            GLib.mkdir_with_parents(dir, 0o755);
            if (GLib.file_test(dir, GLib.FileTest.IS_DIR))
                return dir;
        } catch (e) {
            console.warn(`macshot: cannot create ${dir}: ${e.message}`);
        }
        return GLib.get_home_dir();
    }

    /** 'png' or 'jpg'. */
    get type() {
        const t = normalizeExt(this.gsettings.get_string('type'));
        return t === 'jpg' ? 'jpg' : 'png';
    }

    /** File name prefix (macOS `name`). */
    get name() {
        return sanitizePrefix(this.gsettings.get_string('name'));
    }

    get prefix() {
        return this.name;
    }

    get includeDate() {
        return this.gsettings.get_boolean('include-date');
    }

    get disableShadow() {
        return this.gsettings.get_boolean('disable-shadow');
    }

    get showThumbnail() {
        return this.gsettings.get_boolean('show-thumbnail');
    }

    get rememberSelection() {
        return this.gsettings.get_boolean('remember-selection');
    }

    get showCursor() {
        return this.gsettings.get_boolean('show-cursor');
    }

    /** Capture delay in seconds. */
    get timer() {
        return this.gsettings.get_int('timer');
    }

    get sound() {
        return this.gsettings.get_boolean('sound');
    }

    /** Seconds the floating thumbnail stays up. */
    get thumbnailTimeout() {
        return this.gsettings.get_int('thumbnail-timeout');
    }

    // Gio.Settings pass-throughs.
    get_boolean(key) {
        return this.gsettings.get_boolean(key);
    }

    get_int(key) {
        return this.gsettings.get_int(key);
    }

    get_string(key) {
        return this.gsettings.get_string(key);
    }

    get_strv(key) {
        return this.gsettings.get_strv(key);
    }

    get_value(key) {
        return this.gsettings.get_value(key);
    }

    connect(signal, handler) {
        return this.gsettings.connect(signal, handler);
    }

    disconnect(id) {
        this.gsettings.disconnect(id);
    }

    bind(key, object, property, flags = Gio.SettingsBindFlags.DEFAULT) {
        this.gsettings.bind(key, object, property, flags);
    }
}
