# Wiring e2e (extension.js), recording and lifecycle, with the REAL keybindings and a private
# PipeWire: Record Selected Portion ~3 s → .webm of the right size; Ctrl+Alt+Esc stops;
# Ctrl+Shift+5 during a recording stops; Record Entire Screen; thumbnail hand-off for a
# recording (temp names never '.undefined'); disable/enable leaves no actors, keybindings or
# panel buttons behind (also when disabled mid-recording).
# Run: TIMEOUT=300 tests/e2e/run-test.sh wire_record tests/e2e/wire_record.sh
source $HARNESS/lib.sh; source $HARNESS/core_lib.sh; source $HARNESS/rec_lib.sh; source $HARNESS/tb_lib.sh
setup_input >/dev/null; no_hot_corners; wait_ready
GS show-thumbnail false; GS sound false; GS toolbar-mode capture-selection; nap 0.3
pw_start
pattern_on >/dev/null
X="Main.extensionManager.lookup('macshot@fineanmol').stateObj"
# The recorder's temp dir defaults to ~/.cache/macshot/recordings (the real home); keep this run's
# temp files in the run dir instead. Only the path changes; the wiring under test is untouched.
REDIRECT="$X.recorder._tempDir='$WORK/rectmp'; 'ok'"
Ev "$REDIRECT" >/dev/null
K5() { E "__key(['Control_L','Shift_L','5'])" >/dev/null; nap 0.6; }
res() { [ "$1" = "$2" ] && echo "  PASS $3" || echo "  FAIL $3 (got '$1', want '$2')"; }
rstate() { Ev "String($X.recorder.state)"; }
wait_state() { for i in $(seq 1 ${2:-60}); do [ "$(rstate)" = "$1" ] && return; nap 0.25; done; }
newest_webm() { ls -1t "$WORK/Desktop" | grep '\.webm$' | head -1; }
undef() { find $WORK/rectmp $WORK/rt/macshot $WORK/Desktop -name '*.undefined' 2>/dev/null | wc -l; }
SNAP() { Ev "JSON.stringify({ui: Main.uiGroup.get_n_children(), status: Object.keys(Main.panel.statusArea).sort(), keys: Object.keys(Main.wm._allowedKeybindings).filter(k=>Main.wm._allowedKeybindings[k] && /^(capture-|show-toolbar|stop-recording|cycle-panels)/.test(k)).sort(), modal: Main.modalCount})"; }

echo "== R0 baseline"
BASE=$(SNAP); echo "$BASE"

echo "== R1 Ctrl+Shift+5 → Record Selected Portion → drag 641x401 → Record; ~3 s; Ctrl+Alt+Esc stops"
E "__move(4400,600)" >/dev/null; nap 0.2; K5
click_actor macshotMode-record-selection >/dev/null
drag 3600 200 4241 601
echo "selection: $(Ev "JSON.stringify($X.toolbar.selection)")"
click_actor macshotAction >/dev/null
wait_state recording 80
echo "state=$(rstate) bar=$(Ev "String($X.toolbar.isOpen)") button=$(Ev "String(!!Main.panel.statusArea['macshot-recording'])") temp=$(Ev "String($X.recorder.lastPath)")"
res "$(Ev "String(String($X.recorder.lastPath).endsWith('.webm'))")" true "temp name ends in .webm"
nap 3
stage_shot r1_panel.png
E "__key(['Control_L','Alt_L','Escape'])" >/dev/null
wait_state idle 80; res "$(rstate)" idle "Ctrl+Alt+Esc stopped the recording"
nap 0.5; f=$(newest_webm); echo "file: $f"; p=$(probe "$WORK/Desktop/$f"); echo "$p"
res "$(echo "$p" | grep -o 'vp8 [0-9x]*')" "vp8 640x400" "webm of the selection's size (641x401 → even 640x400)"
dur=$(echo "$p" | sed -n 's/.*dur=\([0-9.]*\).*/\1/p'); res "$(python3 -c "print(2.5<=float('${dur:-0}')<=6)")" True "duration ~3 s ($dur)"
res "$(SNAP)" "$BASE" "no button/keybinding left after stop"

echo "== R2 Record Entire Screen (display 1), Ctrl+Shift+5 while recording stops it"
K5; click_actor macshotMode-record-screen >/dev/null
click_at 4400 300
wait_state recording 80; echo "state=$(rstate)"
nap 2.5
K5
wait_state idle 80; res "$(rstate)" idle "Ctrl+Shift+5 stopped the recording"
res "$(Ev "String($X.toolbar.isOpen)")" false "and did not open the bar"
nap 0.5; f=$(newest_webm); echo "file: $f"; p=$(probe "$WORK/Desktop/$f"); echo "$p"
res "$(echo "$p" | grep -o 'vp8 [0-9x]*')" "vp8 1920x1200" "whole display 1"

echo "== R3 timer 5 + Record: countdown first; ⌘⇧5 during the countdown cancels (no recording)"
GS timer 5
K5; click_actor macshotMode-record-selection >/dev/null; click_actor macshotAction >/dev/null; nap 1.2
echo "countdown=$(actor_rect macshotCountdown) state=$(rstate)"
K5; nap 5; res "$(rstate)" idle "cancelled countdown never started a recording"
GS timer 0

echo "== R4 show-thumbnail on: recording handed to ShowThumbnail (temp .webm in rt/macshot)"
GS show-thumbnail true
K5; click_actor macshotMode-record-selection >/dev/null; click_actor macshotAction >/dev/null
wait_state recording 80; nap 2
n0=$(ls "$WORK/Desktop" | wc -l)
E "__key(['Control_L','Alt_L','Escape'])" >/dev/null; wait_state idle 80; nap 1.5
echo "rt/macshot: $(ls $WORK/rt/macshot 2>&1 | tr '\n' ' ')"
echo "windows: $(Ev "global.get_window_actors().map(a=>a.meta_window.get_title()).join(' | ')")"
echo "Desktop+$(( $(ls "$WORK/Desktop" | wc -l)-n0 )) right after stop"
stage_shot r4_thumb.png
# The visible card is 16 px from display 1's right/bottom edges (window = card + 14 px shadow margin).
gap=$(Ev "const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title().startsWith('macshot-thumbnail-')); if(!w) 'none'; else { const f=w.get_frame_rect(), wa=w.get_work_area_for_monitor(1); (wa.x+wa.width-(f.x+f.width-14))+','+(wa.y+wa.height-(f.y+f.height-14)); }")
res "$gap" "16,16" "thumbnail card 16 px from the right and bottom edges"
grep -i "ShowThumbnail" $WORK/shell.log | tail -3
nap 7; echo "after the thumbnail timeout: Desktop+$(( $(ls "$WORK/Desktop" | wc -l)-n0 ))"
f=$(newest_webm); echo "file: $f"; probe "$WORK/Desktop/$f"
res "$(undef)" 0 "no '.undefined' file anywhere"
GS show-thumbnail false

echo "== R5 disable/enable leaves nothing behind"
Ev "Main.extensionManager.disableExtension('macshot@fineanmol'); 'ok'" >/dev/null; nap 1
OFF=$(SNAP); echo "disabled: $OFF"
res "$(Ev "String(Main.uiGroup.get_n_children())")" "$(echo "$BASE" | python3 -c 'import json,sys;print(json.load(sys.stdin)["ui"])')" "uiGroup children back to baseline"
res "$(Ev "Object.keys(Main.wm._allowedKeybindings).filter(k=>Main.wm._allowedKeybindings[k] && /^(capture-|show-toolbar|stop-recording)/.test(k)).length")" 0 "no macshot keybindings"
K5; res "$(Ev "String(Main.uiGroup.get_children().some(c=>c.name==='macshotToolbarOverlay'))")" false "Ctrl+Shift+5 does nothing while disabled"
Ev "Main.extensionManager.enableExtension('macshot@fineanmol'); 'ok'" >/dev/null; nap 1
Ev "$REDIRECT" >/dev/null
res "$(SNAP)" "$BASE" "after re-enable: same as baseline"
K5; res "$(Ev "String($X.toolbar.isOpen)")" true "Ctrl+Shift+5 works after re-enable"
E "__key(['Escape'])" >/dev/null; nap 0.4

echo "== R6 disable while the bar is open, and while recording"
K5; Ev "Main.extensionManager.disableExtension('macshot@fineanmol'); 'ok'" >/dev/null; nap 1
res "$(Ev 'String(Main.modalCount)')/$(Ev "String(Main.uiGroup.get_children().some(c=>c.name==='macshotToolbarOverlay'))")" "0/false" "bar gone, grab released"
Ev "Main.extensionManager.enableExtension('macshot@fineanmol'); 'ok'" >/dev/null; nap 1; Ev "$REDIRECT" >/dev/null
K5; click_actor macshotMode-record-selection >/dev/null; click_actor macshotAction >/dev/null
wait_state recording 80; nap 1.5; n0=$(ls "$WORK/Desktop" | wc -l)
echo "recording: $(rstate) $(SNAP)"
Ev "Main.extensionManager.disableExtension('macshot@fineanmol'); 'ok'" >/dev/null
for i in $(seq 1 40); do nap 0.25; [ "$(ls "$WORK/Desktop" | wc -l)" -gt $n0 ] && break; done; nap 0.5
echo "disabled mid-recording: Desktop+$(( $(ls "$WORK/Desktop" | wc -l)-n0 )) $(SNAP)"
res "$(Ev "String(Object.keys(Main.panel.statusArea).includes('macshot-recording'))")" false "stop button removed"
res "$(Ev "Object.keys(Main.wm._allowedKeybindings).filter(k=>Main.wm._allowedKeybindings[k] && /^(capture-|show-toolbar|stop-recording)/.test(k)).length")" 0 "stop key removed"
res "$(Ev "String(Main.uiGroup.get_n_children())")" "$(echo "$BASE" | python3 -c 'import json,sys;print(json.load(sys.stdin)["ui"])')" "uiGroup children back to baseline"
f=$(newest_webm); echo "file: $f"; probe "$WORK/Desktop/$f"
Ev "Main.extensionManager.enableExtension('macshot@fineanmol'); 'ok'" >/dev/null; nap 1
res "$(SNAP)" "$BASE" "final re-enable: same as baseline"
res "$(undef)" 0 "no '.undefined' file anywhere"
ls -1 $WORK/rectmp 2>/dev/null | head
echo "== errors"
grep -iE "JS ERROR|macshot:" $WORK/shell.log | grep -iv "thumbnail placer" | tail -20
pw_stop
