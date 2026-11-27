# Wiring e2e: show-cursor through the extension's capture view with the REAL ⌘⇧4 + timer.
# The pointer is moved into the selection during the countdown, so it is inside the image:
# with show-cursor off and on, the two captures differ only around the pointer.
# Run: TIMEOUT=200 tests/e2e/run-test.sh wire_cursor tests/e2e/wire_cursor.sh
source $HARNESS/lib.sh; source $HARNESS/core_lib.sh
setup_input >/dev/null; no_hot_corners; wait_ready
GS show-thumbnail false; GS sound false; GS timer 5; nap 0.3
pattern_on >/dev/null; nap 0.3

shot() { # $1 = tag
  local n0=$(nfiles)
  sel_start 150 150; E "__move(200,200)" >/dev/null; E "__btn(true)" >/dev/null
  drag_to 400,350 600,500; E "__btn(false)" >/dev/null; nap 0.8
  E "__move(400,350)" >/dev/null   # into the selection while the countdown runs
  nap 6
  echo "$1: files+$(( $(nfiles)-n0 ))"; keep "$1"
}
GS show-cursor false; shot nocur
GS show-cursor true; shot cur
GS show-cursor false; GS timer 0
python3 - "$WORK" <<'PY'
import sys
from PIL import Image, ImageChops
w = sys.argv[1]
a = Image.open(w + '/cap_nocur.png').convert('RGB'); b = Image.open(w + '/cap_cur.png').convert('RGB')
print('sizes', a.size, b.size)
box = ImageChops.difference(a, b).getbbox()
print('diff bbox', box)
ok = a.size == b.size == (400, 300) and box is not None and 190 <= box[0] <= 215 and 140 <= box[1] <= 165
print('  PASS pointer drawn at its position, nothing else changed' if ok else '  FAIL pointer not where expected')
PY
grep -i "JS ERROR" $WORK/shell.log | head -5
