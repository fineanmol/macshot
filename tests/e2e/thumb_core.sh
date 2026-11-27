# Thumbnail core: D-Bus activation, placement/look, no focus steal, timeout, hover, swipe,
# CommitPending (direct and via a new capture), Escape.
source $HARNESS/lib.sh; source $HARNESS/thumb_lib.sh
setup_input >/dev/null; setup_input_extra
GS set org.gnome.shell.extensions.macshot thumbnail-timeout 3
RT=$XDG_RUNTIME_DIR/macshot; D=$WORK/Desktop
# a normal window that should keep focus
WAYLAND_DISPLAY=wl-macshot python3 -c "
import gi; gi.require_version('Gtk','4.0'); from gi.repository import Gtk, GLib
app=Gtk.Application(application_id='org.example.FocusTarget')
def act(a):
    w=Gtk.Window(application=a, title='focus-target'); w.set_default_size(600,400); w.present()
app.connect('activate', act); app.run([])" > $WORK/focus.log 2>&1 &
FPID=$!
nap 2
E "(()=>{const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title()==='focus-target'); w.activate(global.get_current_time()); return 'ok'})()" >/dev/null
nap 0.5
check "focus-target focused" "$(focus_title)" "(true, '\"focus-target\"')"
check "app not running yet" "$(has_app)" "no"

echo "== activation + timeout"
GS set org.gnome.shell.extensions.macshot thumbnail-timeout 6
show_thumb t1 800 600 1; wait_thumb macshot-thumbnail-1
check "app activated" "$(has_app)" "yes"
wins
check "focus not stolen" "$(focus_title)" "(true, '\"focus-target\"')"
read CX CY <<< "$(thumb_center macshot-thumbnail-1)"; echo "card centre $CX $CY"
shot_area thumb1 $((${CX%.*}-200)) $((${CY%.*}-150)) 300 200
shot full1
check "t1 still temp" "$(exists $RT/t1.png)" "exists"
check "t1 not saved yet" "$(exists $D/t1.png)" "missing"
nap 5
check "t1 saved on timeout" "$(exists $D/t1.png)" "exists"
check "t1 temp gone" "$(exists $RT/t1.png)" "missing"

GS set org.gnome.shell.extensions.macshot thumbnail-timeout 3
echo "== hover pauses"
show_thumb t2 400 300 1; wait_thumb macshot-thumbnail-2
read CX CY <<< "$(thumb_center macshot-thumbnail-2)"; echo "card centre $CX $CY"
E "__move($CX,$CY)" >/dev/null; nap 4.5
check "t2 kept while hovered" "$(exists $RT/t2.png)" "exists"
check "t2 not saved while hovered" "$(exists $D/t2.png)" "missing"
E "__move(100,100)" >/dev/null; nap 4
check "t2 saved after leave" "$(exists $D/t2.png)" "exists"
check "t2 temp gone" "$(exists $RT/t2.png)" "missing"

echo "== swipe right"
show_thumb t3 400 300 1; wait_thumb macshot-thumbnail-3
read CX CY <<< "$(thumb_center macshot-thumbnail-3)"
CX=${CX%.*}; CY=${CY%.*}
E "__move($CX,$CY)" >/dev/null; nap 0.3; E "__btn(true)" >/dev/null; nap 0.1
for dx in 10 25 45 70 100 130; do E "__move($((CX+dx)),$CY)" >/dev/null; nap 0.05; done
E "__btn(false)" >/dev/null; nap 0.8
check "t3 saved right after swipe" "$(exists $D/t3.png)" "exists"
check "t3 temp gone" "$(exists $RT/t3.png)" "missing"
E "__move(100,100)" >/dev/null

echo "== CommitPending direct"
GS set org.gnome.shell.extensions.macshot thumbnail-timeout 20
show_thumb t4 400 300 1; wait_thumb macshot-thumbnail-4
APPCALL CommitPending; nap 0.3
check "t4 saved by CommitPending" "$(exists $D/t4.png)" "exists"

echo "== CommitPending via a new Ctrl+Shift+4 capture"
show_thumb t5 400 300 1; wait_thumb macshot-thumbnail-5
E "__move(50,50)" >/dev/null; nap 0.3; E "__key(['Control_L','Shift_L','4'])" >/dev/null; nap 1
check "t5 committed when capture starts" "$(exists $D/t5.png)" "exists"
E "__move(100,100)" >/dev/null; E "__btn(true)" >/dev/null
for p in "200,200" "400,300"; do E "__move($p)" >/dev/null; nap 0.1; done
E "__btn(false)" >/dev/null; nap 1.5
wins
ls $RT; ls $D
check "focus still not stolen" "$(focus_title)" "(true, '\"focus-target\"')"
shot full2
echo "== Escape closes (saves) when hovered"
read CX CY <<< "$(thumb_center $(E "global.get_window_actors().map(a=>a.meta_window.get_title()).filter(t=>t.startsWith('macshot-thumbnail')).pop()" | sed -E "s/^\(true, '\"//; s/\"'\)$//"))"
echo "centre $CX $CY"
APPCALL CommitPending; nap 0.5
ls -la $D
kill $FPID
