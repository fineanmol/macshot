# prefs.js in the isolated session: the window renders (Save to, Recording rows, every shortcut
# incl. show-toolbar / stop-recording), and its rows write the right keys.
# Run: tests/e2e/run-test.sh wire_prefs tests/e2e/wire_prefs.sh
source $HARNESS/lib.sh; source $HARNESS/core_lib.sh
setup_input >/dev/null; no_hot_corners; wait_ready >/dev/null
EXT=$MACSHOT_ROOT/extension
mkdir -p $WORK/prefs
cp $EXT/naming.js $EXT/settings.js $EXT/toolbarMath.js $WORK/prefs/
# Outside gnome-shell the ExtensionPreferences base class isn't available: a tiny stand-in.
sed "s|resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js|./stub.js|" $EXT/prefs.js > $WORK/prefs/prefs.js
cat > $WORK/prefs/stub.js <<'JS'
import Gio from 'gi://Gio';
export class ExtensionPreferences {
    getSettings() { return new Gio.Settings({schema_id: 'org.gnome.shell.extensions.macshot'}); }
}
JS
cat > $WORK/prefs/run.js <<'JS'
import Adw from 'gi://Adw?version=1';
import Gtk from 'gi://Gtk?version=4.0';
import GLib from 'gi://GLib';
Adw.init();
const {default: P} = await import('./prefs.js');
const win = new Adw.PreferencesWindow({title: 'macshot prefs'});
new P().fillPreferencesWindow(win);
const s = win._macshotSettings;
const rows = [];
const walk = w => {
    if (w instanceof Adw.PreferencesRow && w.title) rows.push(w);
    for (let c = w.get_first_child(); c; c = c.get_next_sibling()) walk(c);
};
win.set_default_size(640, 1700);
win.present();
const loop = GLib.MainLoop.new(null, false);
GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1500, () => {
    walk(win);
    print('rows: ' + rows.map(r => r.title).join(' | '));
    const target = rows.find(r => r.title === 'Save to');
    target.selected = 1; // Clipboard
    print('save-target after picking row 1: ' + s.get_string('save-target'));
    const folder = rows.find(r => r.title === 'Folder');
    print('Folder row sensitive with clipboard: ' + folder.sensitive);
    target.selected = 0;
    print('save-target after picking row 0: ' + s.get_string('save-target') + ' folder sensitive: ' + folder.sensitive);
    const clicks = rows.find(r => r.title === 'Show mouse clicks');
    clicks.active = true;
    print('show-clicks: ' + s.get_boolean('show-clicks'));
    const mic = rows.find(r => r.title === 'Microphone');
    print('microphone choices: ' + mic.model.get_n_items());
    print('READY');
    return GLib.SOURCE_REMOVE;
});
GLib.timeout_add(GLib.PRIORITY_DEFAULT, 6000, () => { loop.quit(); return GLib.SOURCE_REMOVE; });
loop.run();
JS
(cd $WORK/prefs && GSETTINGS_SCHEMA_DIR=$EXT/schemas WAYLAND_DISPLAY=wl-macshot gjs -m run.js > $WORK/prefs.log 2>&1 &)
for i in $(seq 1 30); do nap 0.3; grep -q READY $WORK/prefs.log && break; done
cat $WORK/prefs.log
Ev "const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title()==='macshot prefs'); w ? (w.move_frame(true,0,0), 'moved') : 'no window'"
nap 1; stage_shot prefs.png
nap 3
