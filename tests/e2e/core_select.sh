# ⌘⇧4: plain drag, modifiers mid-drag, clamping, Esc, click, overlay look, leaks.
source $HARNESS/lib.sh
source $HARNESS/core_lib.sh
setup_input >/dev/null
no_hot_corners
wait_ready
GS show-thumbnail false; GS sound false; nap 0.3
pattern_on >/dev/null; nap 0.5
UI0=$(uichildren); STAGE0=$(Ev "String(global.stage.get_n_children())")
echo "uiGroup children before: $UI0 stage children: $STAGE0"

echo "== A plain drag 100,100 -> 500,400"
sel_start 50 50; E "__move(100,100)" >/dev/null; nap 0.2; E "__btn(true)" >/dev/null; nap 0.1
drag_to 200,200 350,300 500,400; E "__btn(false)" >/dev/null; nap 1.5; keep A
echo "after: overlay=$(overlay_present) $(grab_state)"

echo "== B Shift axis lock (horizontal)"
sel_start 100 500; E "__btn(true)" >/dev/null; nap 0.1; drag_to 200,550 300,600
E "__keydown('Shift_L')" >/dev/null; nap 0.2; drag_to 400,605 450,700 450,800
E "__btn(false)" >/dev/null; nap 0.2; E "__keyup('Shift_L')" >/dev/null; nap 1.3; keep B

echo "== B2 Shift axis lock (vertical), release Shift mid-drag unlocks"
sel_start 1500 100; E "__btn(true)" >/dev/null; nap 0.1; drag_to 1600,150 1700,200
E "__keydown('Shift_L')" >/dev/null; nap 0.2; drag_to 1702,300 1900,400
E "__keyup('Shift_L')" >/dev/null; nap 0.2; drag_to 1800,450
E "__btn(false)" >/dev/null; nap 1.5; keep B2

echo "== C Alt symmetric"
sel_start 1000 500; E "__btn(true)" >/dev/null; nap 0.1; drag_to 1050,530
E "__keydown('Alt_L')" >/dev/null; nap 0.2; drag_to 1100,560
E "__btn(false)" >/dev/null; nap 0.2; E "__keyup('Alt_L')" >/dev/null; nap 1.3; keep C

echo "== D Space moves"
sel_start 100 700; E "__btn(true)" >/dev/null; nap 0.1; drag_to 200,750 300,800
E "__keydown('space')" >/dev/null; nap 0.2; drag_to 350,850 400,900
E "__keyup('space')" >/dev/null; nap 0.2; drag_to 450,950
E "__btn(false)" >/dev/null; nap 1.5; keep D

echo "== E Alt then Shift (symmetric + axis lock)"
sel_start 2000 700; E "__btn(true)" >/dev/null; nap 0.1
E "__keydown('Alt_L')" >/dev/null; nap 0.2; drag_to 2050,720 2100,750
E "__keydown('Shift_L')" >/dev/null; nap 0.2; drag_to 2150,752 2160,900
E "__btn(false)" >/dev/null; nap 0.2; E "__keyup('Shift_L')" >/dev/null; E "__keyup('Alt_L')" >/dev/null; nap 1.3; keep E

echo "== F drag from monitor 0 onto monitor 1 clamps"
sel_start 3300 1300; E "__btn(true)" >/dev/null; nap 0.1; drag_to 3400,1200 3600,1100
E "__btn(false)" >/dev/null; nap 1.5; keep F

echo "== G drag from monitor 1 onto monitor 0 clamps"
sel_start 3700 300; E "__btn(true)" >/dev/null; nap 0.1; drag_to 3500,400 3000,500
E "__btn(false)" >/dev/null; nap 1.5; keep G

echo "== H drag up-left (label inside the rect), stage shot mid-drag"
sel_start 900 900; E "__btn(true)" >/dev/null; nap 0.1; drag_to 800,800 600,700
stage_shot mid_H.png
E "__btn(false)" >/dev/null; nap 1.5; keep H

echo "== I crosshair look (stage shot), then Esc"
sel_start 3000 1000; drag_to 3010,1010; stage_shot cross_I.png
n0=$(nfiles); E "__key(['Escape'])" >/dev/null; nap 0.8
echo "I: files+$(( $(nfiles)-n0 )) overlay=$(overlay_present) state=$(session_state) $(grab_state)"

echo "== J Esc during drag"
n0=$(nfiles); sel_start 500 500; E "__btn(true)" >/dev/null; drag_to 600,600 700,700
E "__key(['Escape'])" >/dev/null; nap 0.3; E "__btn(false)" >/dev/null; nap 1.2
echo "J: files+$(( $(nfiles)-n0 )) overlay=$(overlay_present) state=$(session_state) $(grab_state)"
ls $WORK/rt/macshot 2>/dev/null | head

echo "== K click with no drag keeps crosshair; then a real drag still works"
n0=$(nfiles); sel_start 700 700; E "__btn(true)" >/dev/null; nap 0.1; E "__btn(false)" >/dev/null; nap 1
echo "K: files+$(( $(nfiles)-n0 )) overlay=$(overlay_present) state=$(session_state)"
E "__btn(true)" >/dev/null; drag_to 701,700 701,701; E "__btn(false)" >/dev/null; nap 0.8
echo "K tiny 1px wobble: files+$(( $(nfiles)-n0 )) overlay=$(overlay_present) state=$(session_state)"
E "__move(700,300)" >/dev/null; nap 0.1; E "__btn(true)" >/dev/null; drag_to 800,350 900,400; E "__btn(false)" >/dev/null; nap 1.5; keep K
echo "K after drag: overlay=$(overlay_present) $(grab_state)"

echo "== M Space -> window mode -> Space back -> drag still works"
sel_start 1200 900; E "__key(['space'])" >/dev/null; nap 1.2
echo "M window mode: state=$(session_state) overlay=$(overlay_present) $(grab_state)"
E "__key(['space'])" >/dev/null; nap 1.2
echo "M back: state=$(session_state) overlay=$(overlay_present) $(grab_state)"
E "__move(1200,900)" >/dev/null; E "__btn(true)" >/dev/null; drag_to 1300,950 1400,1000; E "__btn(false)" >/dev/null; nap 1.5; keep M
echo "M after: state=$(session_state) overlay=$(overlay_present) $(grab_state)"
echo "== N Space -> window mode -> Esc"
n0=$(nfiles); sel_start 1200 900; E "__key(['space'])" >/dev/null; nap 1.2; E "__key(['Escape'])" >/dev/null; nap 0.8
echo "N: files+$(( $(nfiles)-n0 )) state=$(session_state) overlay=$(overlay_present) $(grab_state)"

echo "== L leaks: 5 more quick captures + 3 cancels"
for i in 1 2 3 4 5; do sel_start 100 100; E "__btn(true)" >/dev/null; drag_to 150,150 200,180; E "__btn(false)" >/dev/null; nap 1; done
for i in 1 2 3; do sel_start 100 100; E "__key(['Escape'])" >/dev/null; nap 0.4; done
echo "uiGroup children after: $(uichildren) (before $UI0)  stage children: $(Ev "String(global.stage.get_n_children())") (before $STAGE0) $(grab_state)"
Ev "Main.uiGroup.get_children().map(c=>c.name||c.constructor.name).join(',')"

echo "== results"
cmp_region A 100 100 400 300
cmp_region B 100 500 350 100
cmp_region B2 1500 100 300 350
cmp_region C 900 440 200 120
cmp_region D 200 800 250 150
cmp_region E 1840 650 320 100
cmp_region F 3300 1100 140 200
cmp_region G 3440 300 260 200
cmp_region H 600 700 300 200
cmp_region K 700 300 200 100
cmp_region M 1200 900 200 100
