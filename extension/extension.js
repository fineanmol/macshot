// macshot: macOS-style screenshots for GNOME Shell.
//
// enable(): settings, the capturer, the recorder, the ⌘⇧5 toolbar, the five
// keybindings and the thumbnail placer (thumbnailPlacer.js). GNOME's own
// screenshot bindings are left alone: their defaults (Print, Shift+Print,
// Alt+Print, Super+Shift+S …) don't collide with Ctrl+Shift+3/4/5.
//
// this.capturer is a toolbar.js createCaptureView() over capture.js's
// Capturer, so ⌘⇧3, ⌘⇧4 and window mode honour the timer, the save target
// (file / clipboard / preview) and show-cursor the ⌘⇧5 Options menu sets, as
// on macOS. The recorder binds its own stop key (stop-recording) only while
// a recording runs.

import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {MacshotSettings} from './settings.js';
import {Capturer} from './capture.js';
import {SelectionSession} from './selection.js';
import {Toolbar, cancelTimer, createCaptureView, timerRunning} from './toolbar.js';
import {Recorder} from './recorder.js';

// POPUP: as on macOS, the shortcuts also work while a shell menu is open, so
// open menus can be captured (GNOME's own screenshot keys do the same). It
// also lets ⌘⇧5 close the toolbar, whose overlay is modal in POPUP mode.
const KEY_MODES = Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW | Shell.ActionMode.POPUP;

export default class MacshotExtension extends Extension {
    enable() {
        this._gsettings = this.getSettings();
        this.macshotSettings = new MacshotSettings(this._gsettings);
        this.capturer = createCaptureView(new Capturer(this), this.macshotSettings);
        this.recorder = new Recorder({extension: this, settings: this.macshotSettings});
        this.toolbar = new Toolbar({
            extension: this,
            settings: this.macshotSettings,
            capturer: this.capturer,
            recorder: this.recorder,
        });
        this._session = null;
        this._screensBusy = false;
        this._boundKeys = [];
        this._enableToken = {};

        this._addKeybinding('capture-screen', () => this._captureScreens(false));
        this._addKeybinding('capture-screen-clipboard', () => this._captureScreens(true));
        this._addKeybinding('capture-selection', () => this._startSelection(false));
        this._addKeybinding('capture-selection-clipboard', () => this._startSelection(true));
        this._addKeybinding('show-toolbar', () => this._toggleToolbar());

        this._startThumbnailPlacer(this._enableToken).catch(e =>
            logError(e, 'macshot: thumbnail placer'));
    }

    disable() {
        this._enableToken = null;

        for (const name of this._boundKeys)
            Main.wm.removeKeybinding(name);
        this._boundKeys = [];

        // A pending countdown must not fire a capture after disable.
        cancelTimer();

        this._session?.destroy();
        this._session = null;

        this._destroy('toolbar', t => t.destroy());
        // Stops a running recording (the file is still delivered) and
        // removes its top-bar button and stop key.
        this._destroy('recorder', r => r.destroy());

        if (this._placer) {
            const placer = this._placer;
            this._placer = null;
            try {
                if (typeof placer.disable === 'function')
                    placer.disable();
                placer.destroy?.();
            } catch (e) {
                logError(e, 'macshot: stopping thumbnail placer');
            }
        }

        this._destroy('capturer', c => c.destroy());
        this.macshotSettings = null;
        this._gsettings = null;
    }

    _destroy(field, fn) {
        const obj = this[field];
        this[field] = null;
        if (!obj)
            return;
        try {
            fn(obj);
        } catch (e) {
            logError(e, `macshot: destroying ${field}`);
        }
    }

    _addKeybinding(name, handler) {
        const action = Main.wm.addKeybinding(name, this._gsettings,
            Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, KEY_MODES, () => {
                try {
                    handler();
                } catch (e) {
                    logError(e, `macshot: ${name}`);
                }
            });
        if (action === Meta.KeyBindingAction.NONE)
            console.warn(`macshot: could not bind ${name} (taken by another binding?)`);
        else
            this._boundKeys.push(name);
    }

    /** True while a capture UI, a capture or a countdown is in progress. */
    _busy() {
        return !!(this._session || this._screensBusy || this.toolbar?.active || timerRunning());
    }

    _captureScreens(clipboard) {
        if (this._busy())
            return;
        this._screensBusy = true;
        const capturer = this.capturer;
        capturer.captureScreens({clipboard})
            .catch(e => logError(e, 'macshot: capture screens'))
            .finally(() => {
                this._screensBusy = false;
            });
    }

    _startSelection(clipboard) {
        if (this._busy())
            return;
        const session = new SelectionSession({
            settings: this.macshotSettings,
            capturer: this.capturer,
            clipboard,
            onClosed: () => {
                if (this._session === session)
                    this._session = null;
            },
        });
        this._session = session;
        if (!session.open() && this._session === session)
            this._session = null;
    }

    /**
     * ⌘⇧5: a running countdown is cancelled; a running recording stops;
     * an open toolbar closes; otherwise the toolbar opens.
     */
    _toggleToolbar() {
        if (timerRunning()) {
            cancelTimer();
            return;
        }
        const rec = this.recorder;
        if (rec?.isRecording) {
            rec.stop().catch(e => logError(e, 'macshot: stop recording'));
            return;
        }
        if (this.toolbar?.active) {
            this.toolbar.close();
            return;
        }
        // Starting or stopping a recording, or a ⌘⇧3/⌘⇧4 in progress.
        if (this._session || this._screensBusy || (rec && rec.state !== 'idle'))
            return;
        this.toolbar?.open();
    }

    async _startThumbnailPlacer(token) {
        let mod;
        try {
            mod = await import('./thumbnailPlacer.js');
        } catch (e) {
            console.warn(`macshot: thumbnailPlacer.js not loaded: ${e.message}`);
            return;
        }
        if (token !== this._enableToken)
            return; // disabled meanwhile
        const Placer = mod.ThumbnailPlacer ?? mod.default;
        if (typeof Placer !== 'function') {
            console.warn('macshot: thumbnailPlacer.js exports no ThumbnailPlacer');
            return;
        }
        const placer = new Placer({extension: this, settings: this.macshotSettings});
        if (typeof placer.enable === 'function')
            placer.enable();
        else if (typeof placer.start === 'function')
            placer.start();
        this._placer = placer;
    }
}
