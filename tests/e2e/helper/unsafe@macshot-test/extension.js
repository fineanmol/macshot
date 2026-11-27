// Test only. Loaded solely by tests/e2e/run-test.sh inside an isolated headless shell.
import Clutter from 'gi://Clutter'; import GLib from 'gi://GLib'; import Gio from 'gi://Gio';
import Meta from 'gi://Meta'; import Shell from 'gi://Shell'; import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
export default class U extends Extension { enable() { global.context.unsafe_mode = true; Object.assign(globalThis, {Clutter, GLib, Gio, Meta, Shell, St, Main}); } disable() {} }
