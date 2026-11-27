# Wiring e2e (extension.js): the REAL keybindings only. Ctrl+Shift+5 opens/closes the toolbar;
# each of the five modes; Options; the timer with ⌘⇧4 (and ⌘⇧5 cancelling a countdown);
# save-target clipboard / preview with ⌘⇧3 / ⌘⇧4; show-cursor; concurrency guard.
# Run: TIMEOUT=300 tests/e2e/run-test.sh wire_capture tests/e2e/wire_capture.sh
source $HARNESS/lib.sh; source $HARNESS/core_lib.sh; source $HARNESS/tb_lib.sh
setup_input >/dev/null; no_hot_corners; wait_ready
GS show-thumbnail false; GS sound false; nap 0.3
pattern_on >/dev/null; nap 0.3
X="Main.extensionManager.lookup('macshot@fineanmol').stateObj"
ST() { Ev "const x=$X; JSON.stringify({open: x.toolbar.isOpen, active: x.toolbar.active, mode: x.toolbar.mode, modal: Main.modalCount, session: !!x._session})"; }
K5() { E "__key(['Control_L','Shift_L','5'])" >/dev/null; nap 0.6; }
res() { [ "$1" = "$2" ] && echo "  PASS $3" || echo "  FAIL $3 (got '$1', want '$2')"; }
windows() { Ev "global.get_window_actors().map(a=>a.meta_window.get_title()).join(' | ')"; }

echo "== W1 Ctrl+Shift+5 opens the bar on the display under the pointer; again closes it"
E "__move(4400,600)" >/dev/null; nap 0.2
K5; s=$(ST); echo "$s"; res "$(Ev "String($X.toolbar.isOpen)")" true "bar open"
bar=$(actor_rect macshotToolbar); echo "bar: $bar"
IFS=, read bx by bw bh <<< "$bar"; res "$([ $bx -ge 3440 ] && echo yes)" yes "bar on display 1 (under the pointer)"
stage_shot w1_bar.png
K5; res "$(Ev "String($X.toolbar.isOpen)")" false "second Ctrl+Shift+5 closes"
res "$(Ev 'String(Main.modalCount)')" 0 "modal released"

echo "== W2 the five modes (Capture Entire Screen / Window / Portion, Record Screen / Portion)"
E "__move(1700,700)" >/dev/null; nap 0.2; K5
# Capture Selected Window hands straight off to the window picker (bar hidden), so it's last (W2c).
for m in capture-screen capture-selection record-screen record-selection; do
  click_actor macshotMode-$m >/dev/null; res "$(Ev "$X.toolbar.mode")" $m "mode $m"
  res "$(Ev "$X.toolbar._actionButton.get_child().text")" "$(case $m in record*) echo Record;; *) echo Capture;; esac)" "action label for $m"
done
stage_shot w2_record_sel.png
click_actor macshotMode-capture-selection >/dev/null

echo "== W2a Capture Selected Portion: new selection by dragging, Enter captures it"
drag 300 300 900 700; n0=$(nfiles)
E "__key(['Return'])" >/dev/null; nap 2
echo "files+$(( $(nfiles)-n0 )) open=$(Ev "String($X.toolbar.isOpen)")"; keep W2a; cmp_region W2a 300 300 600 400

echo "== W2b Capture Entire Screen: click display 1 captures only it"
K5; click_actor macshotMode-capture-screen >/dev/null; n0=$(nfiles)
click_at 4400 300; nap 2
echo "files+$(( $(nfiles)-n0 ))"; newest 1; keep W2b
res "$(python3 -c "from PIL import Image;print('%dx%d'%Image.open('$WORK/cap_W2b.png').size)" 2>&1)" "1920x1200" "display 1 size"
cmp_region W2b 3440 0 1920 1200

echo "== W2c Capture Selected Window: a GTK window, click captures it"
cat > $WORK/win.py <<'PY'
import sys, gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gdk
title, w, h, color = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
app = Gtk.Application(application_id='org.macshot.e2e.' + title)
def act(a):
    css = Gtk.CssProvider(); css.load_from_string('window.%s { background: %s; }' % (title, color))
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, 800)
    win = Gtk.ApplicationWindow(application=a, title=title, default_width=w, default_height=h)
    win.add_css_class(title); win.set_titlebar(Gtk.Box()); win.present()
app.connect('activate', act); app.run([])
PY
WAYLAND_DISPLAY=wl-macshot python3 $WORK/win.py winA 500 300 '#2060d0' > $WORK/winA.log 2>&1 &
APID=$!; nap 3
Ev "const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title()==='winA'); w.move_frame(true,800,400); 'ok'" >/dev/null; nap 0.8
GS disable-shadow true
E "__move(1700,1000)" >/dev/null; nap 0.2; K5; click_actor macshotMode-capture-window >/dev/null; nap 0.4
echo "picker active: $(Ev "String($X.toolbar.active)") bar open: $(Ev "String($X.toolbar.isOpen)")"
n0=$(nfiles); click_at 1000 500; nap 2.5
echo "files+$(( $(nfiles)-n0 ))"; newest 1
GS disable-shadow false

echo "== W2d window picker from the bar: Esc cancels everything"
K5; click_actor macshotMode-capture-window >/dev/null; nap 0.4
E "__key(['Escape'])" >/dev/null; nap 0.4
res "$(Ev "String($X.toolbar.active)")/$(Ev 'String(Main.modalCount)')" false/0 "Esc in the picker closes it"
K5; E "__key(['Escape'])" >/dev/null; nap 0.4; res "$(Ev "String($X.toolbar.isOpen)")" false "Esc closes the bar"

echo "== W3 Options menu: look, timer, toggles, save-to"
K5; click_actor macshotMode-capture-selection >/dev/null; click_actor macshotOptions >/dev/null; nap 0.3
echo "menu: $(actor_rect macshotToolbarMenu)"
stage_shot w3_menu.png
click_actor macshotMenu-timer-5 >/dev/null; res "$(GG timer)" 5 "Timer 5 via menu"
click_actor macshotOptions >/dev/null; click_actor macshotMenu-timer-0 >/dev/null; res "$(GG timer)" 0 "Timer None via menu"
click_actor macshotOptions >/dev/null; click_actor macshotMenu-save-clipboard >/dev/null; res "$(GG save-target)" "'clipboard'" "Save to Clipboard via menu"
click_actor macshotOptions >/dev/null; click_actor "macshotMenu-save-folder:$WORK/Desktop" >/dev/null; res "$(GG save-target)" "'file'" "Save to folder via menu"
click_actor macshotOptions >/dev/null; click_actor macshotMenu-toggle-show-cursor >/dev/null; res "$(GG show-cursor)" true "Show Mouse Pointer toggled"
click_actor macshotOptions >/dev/null; click_actor macshotMenu-toggle-show-cursor >/dev/null; res "$(GG show-cursor)" false "Show Mouse Pointer toggled back"
click_actor macshotOptions >/dev/null; click_actor macshotMode-record-selection >/dev/null; click_actor macshotOptions >/dev/null; nap 0.3
echo "record menu has clicks+mic: $(Ev "JSON.stringify($X.toolbar.menuModel().map(s=>s.title))")"
stage_shot w3_menu_rec.png
E "__key(['Escape'])" >/dev/null; nap 0.2; E "__key(['Escape'])" >/dev/null; nap 0.3
Ev "$X.toolbar.close(); 'ok'" >/dev/null; GS toolbar-mode capture-selection

echo "== W4 timer 5 with the real ⌘⇧4: countdown over the selection, file after 5 s"
GS timer 5; n0=$(nfiles)
sel_start 50 50; E "__move(100,100)" >/dev/null; nap 0.2; E "__btn(true)" >/dev/null; drag_to 300,250 500,400; E "__btn(false)" >/dev/null; nap 1.2
cd=$(actor_rect macshotCountdown); echo "countdown=$cd files+$(( $(nfiles)-n0 ))"
res "$([ "$cd" != none ] && echo up)" up "countdown visible"
stage_shot w4_countdown.png
nap 5.5; echo "after: files+$(( $(nfiles)-n0 ))"; keep W4; cmp_region W4 100 100 400 300

echo "== W4b ⌘⇧5 during a countdown cancels it (⌘⇧3 + timer)"
n0=$(nfiles); E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 1.3
echo "countdown=$(actor_rect macshotCountdown)"; K5
echo "after ⌘⇧5: countdown=$(actor_rect macshotCountdown) bar=$(Ev "String($X.toolbar.isOpen)")"
nap 6; res "$(( $(nfiles)-n0 ))" 0 "cancelled countdown wrote no file"
GS timer 0

echo "== W4c guard: ⌘⇧3/⌘⇧4 while the bar is open do nothing; ⌘⇧5 while ⌘⇧4 is up does nothing"
K5; n0=$(nfiles); E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 1.5
res "$(( $(nfiles)-n0 ))" 0 "⌘⇧3 ignored while the bar is open"
E "__key(['Control_L','Shift_L','4'])" >/dev/null; nap 0.6
res "$(Ev "String(!!$X._session)")" false "⌘⇧4 ignored while the bar is open"
K5; sel_start 50 50; K5
echo "after ⌘⇧5 in ⌘⇧4: session=$(Ev "String(!!$X._session)") bar=$(Ev "String($X.toolbar.isOpen)")"
E "__key(['Escape'])" >/dev/null; nap 0.5

echo "== W5 save-target clipboard: ⌘⇧3 (main display only, no file) and ⌘⇧4"
GS save-target clipboard; clip_reset; n0=$(nfiles)
E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 2
echo "⌘⇧3: files+$(( $(nfiles)-n0 )) clip: $(clip_check)"
clip_reset; sel_start 50 50; E "__move(100,100)" >/dev/null; E "__btn(true)" >/dev/null; drag_to 200,200 300,250; E "__btn(false)" >/dev/null; nap 1.5
echo "⌘⇧4: files+$(( $(nfiles)-n0 )) clip: $(clip_check)"

echo "== W6 save-target preview: ⌘⇧4 opens Markup, no file"
GS save-target preview; n0=$(nfiles)
sel_start 50 50; E "__move(100,100)" >/dev/null; E "__btn(true)" >/dev/null; drag_to 200,200 300,250; E "__btn(false)" >/dev/null
for i in $(seq 1 30); do nap 0.5; t=$(windows); echo "$t" | grep -q Markup && break; done
echo "files+$(( $(nfiles)-n0 )) windows: $t"; res "$(echo "$t" | grep -c Markup)" 1 "Markup opened for ⌘⇧4"
nap 1; stage_shot w6_markup.png
echo "== W6b save-target preview: ⌘⇧3 opens Markup per display"
E "__key(['Control_L','Shift_L','3'])" >/dev/null
for i in $(seq 1 30); do nap 0.5; t=$(windows); [ "$(echo "$t" | grep -o Markup | wc -l)" -ge 3 ] && break; done
echo "files+$(( $(nfiles)-n0 )) markup windows: $(echo "$t" | grep -o Markup | wc -l) ($t)"
GS save-target file

echo "== W7 show-cursor with ⌘⇧4: capture still exact size"
GS show-cursor true; n0=$(nfiles)
sel_start 50 50; E "__move(1000,500)" >/dev/null; E "__btn(true)" >/dev/null; drag_to 1100,600 1200,700; E "__btn(false)" >/dev/null; nap 2
echo "files+$(( $(nfiles)-n0 ))"; newest 1
GS show-cursor false
kill $APID 2>/dev/null
echo "== errors"
grep -i "JS ERROR\|macshot:" $WORK/shell.log | grep -iv "thumbnail placer" | head -20
