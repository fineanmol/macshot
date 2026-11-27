# Helpers for the app_* e2e tests (sourced after lib.sh and thumb_lib.sh).
RT=$XDG_RUNTIME_DIR/macshot; D=$WORK/Desktop; DOCS=$WORK/Documents
FF=$HOME/.local/bin/ffmpeg
strip() { sed -E "s/^\(true, '\"?//; s/\"?'\)$//"; }
# mkwebm PATH SECONDS [WxH] : VP8 test pattern made with ffmpeg (inside the run dir only)
mkwebm() { $FF -loglevel error -y -f lavfi -i "testsrc=duration=$2:size=${3:-1280x720}:rate=15" -c:v libvpx -b:v 400k "$1"; }
click_at() { E "__move($1,$2)" >/dev/null; nap 0.3; E "__btn(true)" >/dev/null; nap 0.08; E "__btn(false)" >/dev/null; }
park() { E "__move(100,100)" >/dev/null; nap 0.2; }
rightclick() { read CX CY <<< "$(thumb_center $1)"; CX=${CX%.*}; CY=${CY%.*}; E "__move($CX,$CY)" >/dev/null; nap 0.3; E "__btn3(true)" >/dev/null; nap 0.05; E "__btn3(false)" >/dev/null; nap 0.8; }
# popup_rect : "x y w h" of the open popover menu surface
popup_rect() { E "(()=>{const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_window_type()===9); if(!w) return ''; const r=w.get_frame_rect(); return r.x+' '+r.y+' '+r.width+' '+r.height})()" | strip; }
# pick DY : click the menu item DY px below the popup's top edge
pick() { read PX PY PW PH <<< "$(popup_rect)"; [ -z "$PX" ] && { echo "no popup"; return; }
  click_at $((PX+80)) $((PY+$1)); nap 0.8; }
win_rect() { E "(()=>{const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title()==='$1'); if(!w) return ''; const r=w.get_frame_rect(); return r.x+' '+r.y+' '+r.width+' '+r.height})()" | strip; }
markup_title() { E "global.get_window_actors().map(a=>a.meta_window.get_title()).filter(t=>t.startsWith('Markup')).join('|')" | strip; }
clip_text() { E "globalThis.__ct='?'; St.Clipboard.get_default().get_text(St.ClipboardType.CLIPBOARD,(c,t)=>{globalThis.__ct=String(t)}); 'ok'" >/dev/null; nap 0.6; E "__ct" | strip; }
clip_mimes() { E "St.Clipboard.get_default().get_mimetypes(St.ClipboardType.CLIPBOARD).join(',')" | strip; }
clip_bytes() { E "globalThis.__cb='?'; St.Clipboard.get_default().get_content(St.ClipboardType.CLIPBOARD,'$1',(c,b)=>{globalThis.__cb = b ? new TextDecoder().decode(b.get_data()) : 'null'}); 'ok'" >/dev/null; nap 0.6; E "__cb" | strip; }

# fake_player : the default app for video/webm and video/mp4 becomes a script that logs its URI to
# $WORK/opened.txt. Must run before macshot-app is activated (it reads XDG_DATA_DIRS at start).
fake_player() {
  mkdir -p $WORK/share/applications
  printf '#!/bin/sh\necho "$1" >> %s/opened.txt\n' "$WORK" > $WORK/fakeplayer.sh; chmod +x $WORK/fakeplayer.sh
  printf '[Desktop Entry]\nType=Application\nName=Fake Player\nExec=%s/fakeplayer.sh %%u\nMimeType=video/webm;video/mp4;\nNoDisplay=true\n' "$WORK" > $WORK/share/applications/macshot-fakeplayer.desktop
  printf '[Default Applications]\nvideo/webm=macshot-fakeplayer.desktop\nvideo/mp4=macshot-fakeplayer.desktop\n' > $XDG_CONFIG_HOME/mimeapps.list
  dbus-update-activation-environment XDG_DATA_DIRS=$WORK/share:/usr/local/share:/usr/share
}
# fake_files : own org.freedesktop.FileManager1 on the test bus; ShowItems URIs go to $WORK/shown.txt
fake_files() {
python3 - $WORK/shown.txt > $WORK/fakefiles.log 2>&1 <<'EOF2' &
import sys
from gi.repository import Gio, GLib
out = sys.argv[1]
XML = '''<node><interface name="org.freedesktop.FileManager1"><method name="ShowItems">
<arg type="as" direction="in"/><arg type="s" direction="in"/></method></interface></node>'''
info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
def call(conn, sender, path, iface, method, params, inv):
    with open(out, 'a') as f:
        f.write('\n'.join(params.unpack()[0]) + '\n')
    inv.return_value(None)
def acquired(conn, name):
    conn.register_object('/org/freedesktop/FileManager1', info, call, None, None)
Gio.bus_own_name(Gio.BusType.SESSION, 'org.freedesktop.FileManager1', Gio.BusNameOwnerFlags.NONE,
                 acquired, None, None)
GLib.MainLoop().run()
EOF2
FAKE_FILES_PID=$!
}
