# Markup v2 Share menu: Copy (image with markup to the clipboard), Show in Files
# (org.freedesktop.FileManager1.ShowItems, answered here by a fake service on the isolated bus),
# Open With… (portal ask=true or the GTK app chooser).
source $HARNESS/lib.sh; source $HARNESS/mk_lib.sh
setup_input
cat > $WORK/fm1.py <<'PY'
import os, sys
from gi.repository import Gio, GLib
XML = '''<node><interface name="org.freedesktop.FileManager1">
<method name="ShowItems"><arg type="as" name="uris" direction="in"/><arg type="s" name="startup" direction="in"/></method>
</interface></node>'''
info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
def call(conn, sender, path, iface, method, params, inv):
    with open(os.path.join(os.environ['WORK'], 'fm1.log'), 'a') as f:
        f.write('%s %s\n' % (method, params.unpack()[0]))
    inv.return_value(None)
def acquired(conn, name):
    conn.register_object('/org/freedesktop/FileManager1', info, call, None, None)
Gio.bus_own_name(Gio.BusType.SESSION, 'org.freedesktop.FileManager1', Gio.BusNameOwnerFlags.NONE,
                 acquired, None, None)
GLib.MainLoop().run()
PY
python3 -W ignore $WORK/fm1.py & FM_PID=$!
nap 0.5
mk_png $WORK/c.png 600 400
mlaunch $WORK/c.png
click $(S "btn('rect')"); drag $(S "img(100,100)") $(S "img(300,250)")
click $(S "btn('share')"); nap 0.3
wshot share_menu
click $(S "btn('share_copy')"); nap 0.6
E "globalThis.__clip = null; St.Clipboard.get_default().get_content(St.ClipboardType.CLIPBOARD, 'image/png', (c, bytes) => { globalThis.__clip = bytes ? bytes.get_size() : 0; }); 'ok'" > /dev/null
nap 0.6
CLIP=$(E "String(globalThis.__clip)" | sed "s/.*'\(.*\)')/\1/; s/\"//g")
check copy-png "$([ "${CLIP:-0}" -gt 1000 ] 2>/dev/null && echo yes || echo "no ($CLIP)")" "yes"
E "St.Clipboard.get_default().get_content(St.ClipboardType.CLIPBOARD, 'image/png', (c, bytes) => { const f = Gio.File.new_for_path('$WORK/clip.png'); f.replace_contents(bytes.toArray(), null, false, 0, null); }); 'ok'" > /dev/null
nap 0.6
check copy-size "$(pngsize $WORK/clip.png)" "600x400"
check copy-has-markup "$(px $WORK/clip.png 100 175)" "238,40,40,255"
click $(S "btn('share')"); nap 0.3
click $(S "btn('share_show')"); nap 0.8
check show-in-files "$(cat $WORK/fm1.log 2>/dev/null)" "ShowItems ['file://$WORK/c.png']"
click $(S "btn('share')"); nap 0.3
click $(S "btn('share_openwith')"); nap 2
NW=$(E "global.get_window_actors().map(a=>a.meta_window.get_title()).join('|')" | sed "s/.*'\(.*\)')/\1/; s/\"//g")
echo "windows after Open With: $NW"
wshot open_with
check open-with-chooser "$(echo "$NW" | tr '|' '\n' | grep -c '^Open With')" "1"
ls $WORK/rt/macshot/share/ 2>/dev/null | sed 's/^/shared copy: /'
E "__key(['Escape'])" > /dev/null; nap 0.5
kill $APP_PID $FM_PID 2>/dev/null
app_errors
