# Simulates the proposed extension.js wiring (capturer = createCaptureView(raw, settings)) and
# drives the real ⌘⇧3 / ⌘⇧4 keybindings: timer countdown, save-target clipboard/preview.
source $HARNESS/lib.sh
source $HARNESS/core_lib.sh
source $HARNESS/tb_lib.sh
setup_input >/dev/null
no_hot_corners
wait_ready
GS show-thumbnail false; GS sound false; nap 0.3
pattern_on >/dev/null
tb_load
Ev "const ext=Main.extensionManager.lookup('macshot@fineanmol').stateObj; ext.capturer=__tbm.createCaptureView(ext.capturer, ext.macshotSettings); 'ok'"
echo "== X1 timer 5 + ⌘⇧4 drag: countdown over the selection, then the file"
GS timer 5; n0=$(nfiles)
sel_start 50 50; E "__move(100,100)" >/dev/null; nap 0.2; E "__btn(true)" >/dev/null; drag_to 300,250 500,400; E "__btn(false)" >/dev/null; nap 1.2
echo "countdown=$(actor_rect macshotCountdown) files+$(( $(nfiles)-n0 ))"; nap 5.5
echo "after: files+$(( $(nfiles)-n0 ))"; keep X1; cmp_region X1 100 100 400 300
GS timer 0
echo "== X2 save-target clipboard + ⌘⇧3: only the main display, no file"
GS save-target clipboard; clip_reset; n0=$(nfiles)
E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 2
echo "files+$(( $(nfiles)-n0 )) clip: $(clip_check)"
echo "== X3 save-target clipboard + ⌘⇧4"
clip_reset; sel_start 50 50; E "__move(100,100)" >/dev/null; E "__btn(true)" >/dev/null; drag_to 200,200 300,250; E "__btn(false)" >/dev/null; nap 1.5
echo "files+$(( $(nfiles)-n0 )) clip: $(clip_check)"
echo "== X4 save-target preview + ⌘⇧4 opens Markup"
GS save-target preview
sel_start 50 50; E "__move(100,100)" >/dev/null; E "__btn(true)" >/dev/null; drag_to 200,200 300,250; E "__btn(false)" >/dev/null
for i in $(seq 1 30); do nap 0.5; t=$(Ev "global.get_window_actors().map(a=>a.meta_window.get_title()).join(' | ')"); echo "$t" | grep -q Markup && break; done
echo "files+$(( $(nfiles)-n0 )) windows: $t"
GS save-target file
grep -i "JS ERROR\|macshot:" $WORK/shell.log | grep -iv "thumbnail placer" | head
