# Esc cancels a capture-timer countdown (toolbar.js runWithTimer grabs Escape while counting),
# with the real ⌘⇧3 and ⌘⇧4 keys, and the grab is released afterwards.
# Run: TIMEOUT=200 tests/e2e/run-test.sh wire_esc tests/e2e/wire_esc.sh
source $HARNESS/lib.sh; source $HARNESS/core_lib.sh; source $HARNESS/tb_lib.sh
setup_input >/dev/null; no_hot_corners; wait_ready
GS show-thumbnail false; GS sound false; nap 0.3
res() { [ "$1" = "$2" ] && echo "  PASS $3" || echo "  FAIL $3 (got '$1', want '$2')"; }
# escfree : 'yes' when nobody holds a global Escape accelerator (a fresh grab succeeds)
escfree() { Ev "(()=>{const a=global.display.grab_accelerator('Escape',Meta.KeyBindingFlags.NONE); if(!a) return 'no'; global.display.ungrab_accelerator(a); return 'yes'})()"; }

res "$(escfree)" yes "Esc not grabbed before any countdown"

echo "== E1 ⌘⇧3 with timer 5, Esc during the countdown"
GS timer 5; n0=$(nfiles)
E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 1.3
res "$([ "$(actor_rect macshotCountdown)" != none ] && echo up)" up "countdown visible"
res "$(escfree)" no "Esc grabbed during the countdown"
stage_shot e1_countdown.png
E "__key(['Escape'])" >/dev/null; nap 0.5
res "$(actor_rect macshotCountdown)" none "Esc removed the countdown"
res "$(escfree)" yes "Esc released after the cancel"
nap 5; res "$(( $(nfiles)-n0 ))" 0 "cancelled countdown wrote no file"

echo "== E2 ⌘⇧4 selection with timer 5, Esc during the countdown"
n0=$(nfiles)
sel_start 50 50; E "__move(100,100)" >/dev/null; nap 0.2; E "__btn(true)" >/dev/null
drag_to 300,250 500,400; E "__btn(false)" >/dev/null; nap 1.2
res "$([ "$(actor_rect macshotCountdown)" != none ] && echo up)" up "countdown visible"
E "__key(['Escape'])" >/dev/null; nap 0.5
res "$(actor_rect macshotCountdown)" none "Esc removed the countdown"
nap 5; res "$(( $(nfiles)-n0 ))" 0 "cancelled countdown wrote no file"

echo "== E3 an uncancelled countdown still captures, and releases Esc"
n0=$(nfiles); E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 7
res "$(( $(nfiles)-n0 ))" 2 "⌘⇧3 after the countdown wrote one file per display"
res "$(escfree)" yes "Esc released after a completed countdown"
res "$(Ev 'String(Main.modalCount)')" 0 "no modal left"
GS timer 0
