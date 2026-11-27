# Video thumbnails (PLAN §1.4 "the thumbnail of the video appears"): poster + play badge +
# duration, deferred save on timeout and swipe, click opens the player, right-click menu.
source $HARNESS/lib.sh; source $HARNESS/thumb_lib.sh; source $HARNESS/app_lib.sh
mkdir -p $DOCS $XDG_CONFIG_HOME $RT
printf 'XDG_DESKTOP_DIR="%s"\nXDG_DOCUMENTS_DIR="%s"\n' "$D" "$DOCS" > $XDG_CONFIG_HOME/user-dirs.dirs
got=$(python3 -c "from gi.repository import GLib; print(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS))")
[ "$got" != "$DOCS" ] && { echo "ABORT: Documents resolves to $got"; exit 1; }
check "app not running yet" "$(has_app)" "no"
fake_player; fake_files
setup_input >/dev/null; setup_input_extra
GS set org.gnome.shell.extensions.macshot thumbnail-timeout 3
REC='Screen Recording 2026-11-27 at 10.00.0'

echo "== thumbnail shows the poster, play badge and duration"
mkwebm $RT/v1.webm 3; cp $RT/v1.webm $WORK/v1.orig
APPCALL ShowThumbnail "$RT/v1.webm" "$D/${REC}1.webm" 1; wait_thumb macshot-thumbnail-1
read X Y W H <<< "$(win_rect macshot-thumbnail-1)"; echo "thumb-1 rect: $X $Y $W $H"
check "16:9 card (240x135 + 2*14 margin)" "$W $H" "268 163"
shot_area vthumb $((X-20)) $((Y-20)) $((W+40)) $((H+40))
nap 4
check "v1 saved on timeout" "$(exists "$D/${REC}1.webm")" "exists"
check "v1 temp gone" "$(exists $RT/v1.webm)" "missing"
check "v1 bytes intact" "$(cmp -s "$D/${REC}1.webm" $WORK/v1.orig && echo same)" "same"

echo "== swipe right saves at once"
GS set org.gnome.shell.extensions.macshot thumbnail-timeout 30
mkwebm $RT/v2.webm 2
APPCALL ShowThumbnail "$RT/v2.webm" "$D/${REC}2.webm" 1; wait_thumb macshot-thumbnail-2
read CX CY <<< "$(thumb_center macshot-thumbnail-2)"; CX=${CX%.*}; CY=${CY%.*}
E "__move($CX,$CY)" >/dev/null; nap 0.3; E "__btn(true)" >/dev/null; nap 0.1
for dx in 10 25 45 70 100 130; do E "__move($((CX+dx)),$CY)" >/dev/null; nap 0.05; done
E "__btn(false)" >/dev/null; nap 0.8; park
check "v2 saved by swipe" "$(exists "$D/${REC}2.webm")" "exists"
check "v2 not opened (no click)" "$(cat $WORK/opened.txt 2>/dev/null)" ""

echo "== click saves, then opens the saved file in the default player"
mkwebm $RT/v3.webm 2
APPCALL ShowThumbnail "$RT/v3.webm" "$D/${REC}3.webm" 1; wait_thumb macshot-thumbnail-3
read CX CY <<< "$(thumb_center macshot-thumbnail-3)"; click_at ${CX%.*} ${CY%.*}; park
for i in $(seq 1 20); do [ -s $WORK/opened.txt ] && break; nap 0.3; done
check "v3 saved before opening" "$(exists "$D/${REC}3.webm")" "exists"
WANT=$(python3 -c "import sys; from gi.repository import Gio; print(Gio.File.new_for_path(sys.argv[1]).get_uri())" "$D/${REC}3.webm")
GOT=$(cat $WORK/opened.txt 2>/dev/null)
check "player got the saved file" "$([ "$GOT" = "$WANT" ] || [ "$GOT" = "$D/${REC}3.webm" ] && echo yes || echo "no: $GOT")" "yes"
check "no Markup window for a video" "$(markup_title)" ""

echo "== right-click menu: no 'Open in Markup'"
mkwebm $RT/v4.webm 2
APPCALL ShowThumbnail "$RT/v4.webm" "$D/${REC}4.webm" 1; wait_thumb macshot-thumbnail-4
rightclick macshot-thumbnail-4
read PX PY PW PH <<< "$(popup_rect)"; echo "menu rect: $PX $PY $PW $PH"
shot_area vmenu $((PX-10)) $((PY-10)) $((PW+20)) $((PH+20))
E "__key(['Escape'])" >/dev/null; nap 0.4; park
APPCALL CommitPending >/dev/null; nap 0.5
check "v4 saved by CommitPending" "$(exists "$D/${REC}4.webm")" "exists"

# Menu rows (offsets from the popup's top edge, see vmenu.png): Save to Desktop 23, Save to
# Documents 55, Copy 87, Show in Files 132, Delete 176, Close 208.
menu_on() { # N : show v<N>.webm and open its menu
  mkwebm $RT/v$1.webm 2
  APPCALL ShowThumbnail "$RT/v$1.webm" "$D/${REC}$1.webm" 1 >/dev/null; wait_thumb macshot-thumbnail-$1
  rightclick macshot-thumbnail-$1; }
uri_of() { python3 -c "import sys; from gi.repository import Gio; print(Gio.File.new_for_path(sys.argv[1]).get_uri())" "$1"; }

echo "== Save to Documents"
menu_on 5; pick 55; park
check "v5 in Documents" "$(exists "$DOCS/${REC}5.webm")" "exists"
check "v5 not on Desktop" "$(exists "$D/${REC}5.webm")" "missing"

echo "== Copy: saved, and the file is on the clipboard"
menu_on 6; pick 87; park; nap 0.5
check "v6 saved" "$(exists "$D/${REC}6.webm")" "exists"
echo "clipboard mimetypes: $(clip_mimes)"
CB=$(clip_bytes text/uri-list); echo "text/uri-list: $CB"
check "clipboard has the file (text/uri-list)" "$(echo "$CB" | grep -qF "$(uri_of "$D/${REC}6.webm")" && echo yes)" "yes"
check "clipboard has gnome-copied-files" "$(clip_mimes | grep -q x-special/gnome-copied-files && echo yes)" "yes"

echo "== Show in Files: saved, then revealed"
menu_on 7; pick 132; park
for i in $(seq 1 15); do [ -s $WORK/shown.txt ] && break; nap 0.3; done
check "v7 saved" "$(exists "$D/${REC}7.webm")" "exists"
check "FileManager1.ShowItems got v7" "$(cat $WORK/shown.txt 2>/dev/null)" "$(uri_of "$D/${REC}7.webm")"

echo "== Delete"
menu_on 8; pick 176; park
check "v8 deleted" "$(exists "$D/${REC}8.webm")/$(exists $RT/v8.webm)" "missing/missing"

echo "== Close saves"
menu_on 9; pick 208; park
check "v9 saved by Close" "$(exists "$D/${REC}9.webm")" "exists"

echo "== drag out into a drop target: nicely named file, nothing saved"
WAYLAND_DISPLAY=wl-macshot python3 -c "
import gi, os, sys; gi.require_version('Gtk','4.0'); gi.require_version('Gdk','4.0'); from gi.repository import Gtk, Gdk
out=sys.argv[1]
app=Gtk.Application(application_id='org.example.DropTarget')
def act(a):
    w=Gtk.Window(application=a, title='drop-target'); w.set_default_size(800,600)
    box=Gtk.Box(); box.set_hexpand(True); box.set_vexpand(True); w.set_child(box)
    t=Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
    def drop(t, value, x, y):
        open(out,'w').write('\n'.join('%s %d' % (f.get_path(), os.path.getsize(f.get_path())) for f in value.get_files())); return True
    t.connect('drop', drop); box.add_controller(t); w.present()
app.connect('activate', act); app.run([])" $WORK/dropped.txt > $WORK/drop.log 2>&1 &
TPID=$!
nap 2
read TX TY TW TH <<< "$(win_rect drop-target)"; TX=$((TX+TW/2)); TY=$((TY+TH/2))
mkwebm $RT/v10.webm 2; SZ=$(stat -c %s $RT/v10.webm)
APPCALL ShowThumbnail "$RT/v10.webm" "$D/${REC}10.webm" 1 >/dev/null; wait_thumb macshot-thumbnail-10
read CX CY <<< "$(thumb_center macshot-thumbnail-10)"; CX=${CX%.*}; CY=${CY%.*}
E "__move($CX,$CY)" >/dev/null; nap 0.3; E "__btn(true)" >/dev/null; nap 0.1
for f in 1 2 3 5 8 12 20; do E "__move($(( CX - f*2 )),$(( CY - f*3 )))" >/dev/null; nap 0.05; done
for f in 0.2 0.4 0.6 0.8 1.0; do E "__move($(python3 -c "print(int($CX+($TX-$CX)*$f))"),$(python3 -c "print(int($CY+($TY-$CY)*$f))"))" >/dev/null; nap 0.1; done
nap 0.3; E "__btn(false)" >/dev/null; nap 1.5; park
echo "dropped: $(cat $WORK/dropped.txt 2>/dev/null)"
check "drop got '${REC}10.webm' with all bytes" "$(sed -E 's|.*/||' $WORK/dropped.txt 2>/dev/null)" "${REC}10.webm $SZ"
check "v10 not saved to Desktop" "$(exists "$D/${REC}10.webm")" "missing"
kill $TPID 2>/dev/null

echo "== a recording without final_path is refused (the extension then saves it itself)"
mkwebm $RT/v11.webm 1
ERR=$(APPCALL ShowThumbnail "$RT/v11.webm" "" 1 2>&1)
check "empty final_path refused" "$(echo "$ERR" | grep -q Denied && echo yes)" "yes"
check "v11 left in place" "$(exists $RT/v11.webm)" "exists"

echo "== an undecodable .webm falls back to saving directly"
head -c 4000 /dev/urandom > $RT/bad.webm
APPCALL ShowThumbnail "$RT/bad.webm" "$D/bad.webm" 1 >/dev/null; nap 1
check "bad.webm saved directly" "$(exists $D/bad.webm)/$(exists $RT/bad.webm)" "exists/missing"

echo "== mp4 works too"
$FF -loglevel error -y -f lavfi -i testsrc=duration=2:size=640x480:rate=15 -pix_fmt yuv420p $RT/v12.mp4
APPCALL ShowThumbnail "$RT/v12.mp4" "$D/${REC}12.mp4" 0 >/dev/null; wait_thumb macshot-thumbnail-12
read X Y W H <<< "$(win_rect macshot-thumbnail-12)"; echo "thumb-12 rect: $X $Y $W $H"
check "4:3 card (213x160 + margins)" "$W $H" "241 188"
shot_area vmp4 $((X-20)) $((Y-20)) $((W+40)) $((H+40))
APPCALL CommitPending >/dev/null; nap 0.5
check "v12 saved" "$(exists "$D/${REC}12.mp4")" "exists"
echo "windows: $(wins)"
ls -la "$D" "$RT"
kill $FAKE_FILES_PID 2>/dev/null
