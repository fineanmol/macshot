// macshot preferences: every non-keybinding key of the schema.

import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

import {expandPath} from './naming.js';
import {KEYBINDING_KEYS} from './settings.js';
import {microphoneItems, parseSources} from './toolbarMath.js';

const TYPES = [['png', 'PNG'], ['jpg', 'JPEG']];
const TIMERS = [[0, 'None'], [5, '5 seconds'], [10, '10 seconds']];
// save-target values ('file' = the folder above).
const TARGETS = [['file', 'Folder'], ['clipboard', 'Clipboard'], ['preview', 'Preview (Markup)']];
const SHORTCUT_TITLES = {
    'capture-screen': 'Capture entire screen',
    'capture-screen-clipboard': 'Capture entire screen to clipboard',
    'capture-selection': 'Capture selection',
    'capture-selection-clipboard': 'Capture selection to clipboard',
    'show-toolbar': 'Screenshot and recording toolbar',
    'stop-recording': 'Stop recording',
};

Gio._promisify(Gio.Subprocess.prototype, 'communicate_utf8_async', 'communicate_utf8_finish');

/** Input devices from `pactl -f json list sources`; [] when pactl is missing or fails. */
async function listMicrophones() {
    if (!GLib.find_program_in_path('pactl'))
        return [];
    try {
        const proc = Gio.Subprocess.new(['pactl', '-f', 'json', 'list', 'sources'],
            Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
        const [stdout] = await proc.communicate_utf8_async(null, null);
        return proc.get_successful() ? parseSources(stdout ?? '') : [];
    } catch {
        return [];
    }
}

/**
 * The microphone choice: None plus every input; the list is filled in once pactl answers.
 */
function microphoneRow(settings) {
    const row = new Adw.ComboRow({
        title: 'Microphone',
        subtitle: 'Recorded with the screen',
    });
    let items = [];
    let updating = false;
    let sources = [];
    const rebuild = () => {
        updating = true;
        items = microphoneItems(settings.get_string('microphone'), sources);
        row.model = Gtk.StringList.new(items.map(i => i.label));
        const i = items.findIndex(it => it.checked);
        row.selected = Math.max(0, i);
        updating = false;
    };
    rebuild();
    row.connect('notify::selected', () => {
        const item = items[row.selected];
        if (!updating && item && item.id !== settings.get_string('microphone'))
            settings.set_string('microphone', item.id);
    });
    const id = settings.connect('changed::microphone', () => {
        if (!updating)
            rebuild();
    });
    row.connect('destroy', () => settings.disconnect(id));
    listMicrophones().then(list => {
        sources = list;
        rebuild();
    }).catch(() => {});
    return row;
}

Gio._promisify(Gtk.FileDialog.prototype, 'select_folder', 'select_folder_finish');

function displayPath(path) {
    const home = GLib.get_home_dir();
    const full = expandPath(path, home);
    if (full === home)
        return '~';
    return full.startsWith(`${home}/`) ? `~/${full.slice(home.length + 1)}` : full;
}

function switchRow(settings, key, title, subtitle = '') {
    const row = new Adw.SwitchRow({title, subtitle});
    settings.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT);
    return row;
}

/**
 * A combo row over a fixed list of [value, label] choices, kept in sync with
 * `key` (read with getter, written with setter).
 */
function choiceRow(settings, key, title, choices, get, set) {
    const row = new Adw.ComboRow({
        title,
        model: Gtk.StringList.new(choices.map(([, label]) => label)),
    });
    const sync = () => {
        const i = choices.findIndex(([v]) => v === get(key));
        if (i >= 0 && row.selected !== i)
            row.selected = i;
    };
    sync();
    row.connect('notify::selected', () => {
        const choice = choices[row.selected];
        if (choice && choice[0] !== get(key))
            set(key, choice[0]);
    });
    const id = settings.connect(`changed::${key}`, sync);
    row.connect('destroy', () => settings.disconnect(id));
    return row;
}

export default class MacshotPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        window._macshotSettings = settings; // keep alive with the window
        window.set_default_size(640, 720);

        const page = new Adw.PreferencesPage({
            title: 'Screenshots',
            icon_name: 'applets-screenshooter-symbolic',
        });
        window.add(page);

        // ---- Output
        const output = new Adw.PreferencesGroup({
            title: 'Output',
            description: 'Applies to ⌘⇧3, ⌘⇧4 and window captures.',
        });
        page.add(output);

        const locationRow = new Adw.ActionRow({title: 'Folder'});
        const updateLocation = () => {
            locationRow.subtitle = displayPath(settings.get_string('location'));
        };
        updateLocation();
        const locId = settings.connect('changed::location', updateLocation);
        locationRow.connect('destroy', () => settings.disconnect(locId));

        const chooseButton = new Gtk.Button({
            icon_name: 'folder-open-symbolic',
            valign: Gtk.Align.CENTER,
            tooltip_text: 'Choose folder…',
        });
        chooseButton.add_css_class('flat');
        chooseButton.connect('clicked', async () => {
            const dialog = new Gtk.FileDialog({title: 'Save Screenshots To', modal: true});
            const current = expandPath(settings.get_string('location'), GLib.get_home_dir());
            if (GLib.file_test(current, GLib.FileTest.IS_DIR))
                dialog.initial_folder = Gio.File.new_for_path(current);
            try {
                const folder = await dialog.select_folder(window, null);
                const path = folder?.get_path();
                if (path)
                    settings.set_string('location', displayPath(path));
            } catch (e) {
                if (!e.matches?.(Gtk.DialogError, Gtk.DialogError.DISMISSED) &&
                    !e.matches?.(Gtk.DialogError, Gtk.DialogError.CANCELLED))
                    logError(e, 'macshot: choosing folder');
            }
        });
        const resetButton = new Gtk.Button({
            icon_name: 'edit-undo-symbolic',
            valign: Gtk.Align.CENTER,
            tooltip_text: 'Back to ~/Desktop',
        });
        resetButton.add_css_class('flat');
        resetButton.connect('clicked', () => settings.reset('location'));
        locationRow.add_suffix(resetButton);
        locationRow.add_suffix(chooseButton);
        locationRow.activatable_widget = chooseButton;
        output.add(locationRow);

        const targetRow = choiceRow(settings, 'save-target', 'Save to', TARGETS,
            k => settings.get_string(k), (k, v) => settings.set_string(k, v));
        targetRow.subtitle = 'Also set from the ⌘⇧5 Options menu';
        output.add(targetRow);
        const syncTarget = () => {
            locationRow.sensitive = settings.get_string('save-target') === 'file';
        };
        syncTarget();
        const targetId = settings.connect('changed::save-target', syncTarget);
        locationRow.connect('destroy', () => settings.disconnect(targetId));

        output.add(choiceRow(settings, 'type', 'Format', TYPES,
            k => settings.get_string(k), (k, v) => settings.set_string(k, v)));

        const nameRow = new Adw.EntryRow({title: 'File name prefix', show_apply_button: true});
        nameRow.text = settings.get_string('name');
        nameRow.connect('apply', () => {
            const text = nameRow.text.trim();
            if (text)
                settings.set_string('name', text);
            else
                settings.reset('name');
        });
        const nameId = settings.connect('changed::name', () => {
            if (nameRow.text !== settings.get_string('name'))
                nameRow.text = settings.get_string('name');
        });
        nameRow.connect('destroy', () => settings.disconnect(nameId));
        output.add(nameRow);

        output.add(switchRow(settings, 'include-date', 'Include date and time in the name',
            'Screenshot 2026-11-25 at 10.15.30.png'));

        // ---- Capture
        const capture = new Adw.PreferencesGroup({title: 'Capture'});
        page.add(capture);
        capture.add(switchRow(settings, 'sound', 'Shutter sound',
            'Muted together with system sounds'));
        capture.add(switchRow(settings, 'show-cursor', 'Show mouse pointer',
            'Include the pointer in screenshots and recordings'));
        capture.add(switchRow(settings, 'disable-shadow', 'Window captures without shadow',
            'Option-click does this for a single capture'));
        capture.add(choiceRow(settings, 'timer', 'Timer', TIMERS,
            k => settings.get_int(k), (k, v) => settings.set_int(k, v)));
        capture.add(switchRow(settings, 'remember-selection', 'Remember last selection',
            'The ⌘⇧5 toolbar starts with the previous rectangle'));

        // ---- Floating thumbnail
        const thumb = new Adw.PreferencesGroup({
            title: 'Floating Thumbnail',
            description: 'The file is written when the thumbnail goes away.',
        });
        page.add(thumb);
        const showThumb = switchRow(settings, 'show-thumbnail', 'Show floating thumbnail');
        thumb.add(showThumb);
        const timeoutRow = new Adw.SpinRow({
            title: 'Seconds on screen',
            adjustment: new Gtk.Adjustment({
                lower: 1, upper: 60, step_increment: 1, page_increment: 5,
            }),
            digits: 0,
        });
        settings.bind('thumbnail-timeout', timeoutRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        settings.bind('show-thumbnail', timeoutRow, 'sensitive', Gio.SettingsBindFlags.GET);
        thumb.add(timeoutRow);

        // ---- Recording
        const recording = new Adw.PreferencesGroup({
            title: 'Recording',
            description: 'Recordings are WebM files named “Screen Recording …”.',
        });
        page.add(recording);
        recording.add(switchRow(settings, 'show-clicks', 'Show mouse clicks',
            'Draw a ring around each click'));
        recording.add(microphoneRow(settings));

        // ---- Shortcuts (read-only summary; edit with gsettings / dconf)
        const keys = new Adw.PreferencesGroup({
            title: 'Shortcuts',
            description: 'Change them with dconf under /org/gnome/shell/extensions/macshot/.',
        });
        page.add(keys);
        for (const key of KEYBINDING_KEYS) {
            const title = SHORTCUT_TITLES[key] ?? key;
            const row = new Adw.ActionRow({title});
            const label = new Gtk.ShortcutLabel({
                accelerator: settings.get_strv(key)[0] ?? '',
                disabled_text: 'Disabled',
                valign: Gtk.Align.CENTER,
            });
            const id = settings.connect(`changed::${key}`, () => {
                label.accelerator = settings.get_strv(key)[0] ?? '';
            });
            row.connect('destroy', () => settings.disconnect(id));
            row.add_suffix(label);
            keys.add(row);
        }
    }
}
