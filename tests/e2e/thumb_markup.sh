# Click opens Markup; closing Markup commits the capture; focus returns; the app exits when idle.
source $HARNESS/lib.sh; source $HARNESS/thumb_lib.sh
setup_input >/dev/null; setup_input_extra
GS set org.gnome.shell.extensions.macshot thumbnail-timeout 5
RT=$XDG_RUNTIME_DIR/macshot; D=$WORK/Desktop
WAYLAND_DISPLAY=wl-macshot python3 -c "
import gi; gi.require_version('Gtk','4.0'); from gi.repository import Gtk
app=Gtk.Application(application_id='org.example.FocusTarget')
def act(a):
    w=Gtk.Window(application=a, title='focus-target'); w.set_default_size(600,400); w.present()
app.connect('activate', act); app.run([])" > $WORK/focus.log 2>&1 &
FPID=$!
nap 2
E "(()=>{const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title()==='focus-target'); w.activate(global.get_current_time()); return 'ok'})()" >/dev/null
nap 0.5
click_at() { E "__move($1,$2)" >/dev/null; nap 0.3; E "__btn(true)" >/dev/null; nap 0.08; E "__btn(false)" >/dev/null; }
markup_title() { E "global.get_window_actors().map(a=>a.meta_window.get_title()).filter(t=>t.startsWith('Markup')).join('|')" | sed -E "s/^\(true, '\"?//; s/\"?'\)$//"; }

echo "== click opens Markup"
show_thumb k1 800 600 1; wait_thumb macshot-thumbnail-1
read CX CY <<< "$(thumb_center macshot-thumbnail-1)"; click_at ${CX%.*} ${CY%.*}
for i in $(seq 1 20); do [ -n "$(markup_title)" ] && break; nap 0.3; done
MT=$(markup_title); echo "markup window: $MT"
check "Markup window opened" "$(echo "$MT" | grep -q '^Markup — ' && echo yes || echo no)" "yes"
E "__move(100,100)" >/dev/null
nap 6
check "k1 not committed while Markup open" "$(exists $RT/k1.png)/$(exists $D/k1.png)" "exists/missing"
echo "windows: $(wins)"
echo "focus: $(focus_title)"
shot markup_open
echo "== CommitPending while Markup is open leaves it alone"
APPCALL CommitPending >/dev/null; nap 0.5
check "k1 still pending after CommitPending" "$(exists $RT/k1.png)/$(exists $D/k1.png)" "exists/missing"
echo "== closing Markup commits"
E "(()=>{const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title().startsWith('Markup')); w.delete(global.get_current_time()); return 'ok'})()" >/dev/null
nap 2
echo "windows after close: $(wins)"
shot markup_closed
check "Markup closed" "$(markup_title)" ""
check "k1 saved after Markup closed" "$(exists $D/k1.png)" "exists"
check "k1 temp gone" "$(exists $RT/k1.png)" "missing"
check "no thumbnail windows left" "$(E "global.get_window_actors().filter(a=>a.meta_window.get_title().startsWith('macshot-thumbnail')).length")" "(true, '0')"
echo "focus after Markup closed: $(focus_title)"

echo "== app exits after idle timeout"
check "app still running right after" "$(has_app)" "yes"
for i in $(seq 1 80); do [ "$(has_app)" = no ] && break; nap 1; done
echo "app gone after ~${i}s"
check "app exited when idle" "$(has_app)" "no"
kill $FPID
