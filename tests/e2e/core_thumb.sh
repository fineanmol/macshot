# ⌘⇧3 with the floating thumbnail on: deferred save, thumbnails not in the next capture;
# ⌘⇧3 / ⌘⇧4 while a shell popup menu is open.
source $HARNESS/lib.sh
source $HARNESS/core_lib.sh
setup_input >/dev/null
no_hot_corners
wait_ready
GS show-thumbnail true; GS thumbnail-timeout 4; GS sound false; nap 0.3
pattern_on >/dev/null; nap 0.5
echo "== T1 Ctrl+Shift+3 with thumbnails"
E "__move(2000,700)" >/dev/null
E "__key(['Control_L','Shift_L','3'])" >/dev/null
for i in $(seq 1 30); do n=$(Ev "String(global.get_window_actors().filter(a=>a.meta_window.get_title()?.startsWith('macshot-thumbnail-')).length)"); [ "$n" -ge 2 ] && break; nap 0.3; done
echo "thumbnail windows=$n files=$(nfiles)"
Ev "global.get_window_actors().map(a=>{const w=a.meta_window; const r=w.get_frame_rect(); return [w.get_title(),r.x,r.y,r.width,r.height,a.visible].join(',')}).join(' | ')"
stage_shot thumbs_T1.png
nap 1; Ev "global.get_window_actors().map(a=>{const w=a.meta_window; const r=w.get_frame_rect(); return [w.get_title(),r.x,r.y,r.width,r.height].join(',')}).join(' | ')"
echo "== T2 second Ctrl+Shift+3 while thumbnails are up"
E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 1.5
echo "files after second press (first pair committed)=$(nfiles)"; ls -1 $WORK/Desktop | sort | sed 's/^/  /'
for i in $(seq 1 30); do [ "$(nfiles)" -ge 4 ] && break; nap 0.5; done
nap 1; echo "files=$(nfiles)"; ls -1 $WORK/Desktop | sort | sed 's/^/  /'
Ev "String(global.get_window_actors().filter(a=>a.meta_window.get_title()?.startsWith('macshot-thumbnail-')).length)"
stage_shot clean_T2.png
python3 - "$WORK" <<'PY'
import sys, os
from PIL import Image, ImageChops
w = sys.argv[1]; d = sorted(os.listdir(w + '/Desktop'))
full = Image.open(w + '/clean_T2.png').convert('RGB')
geo = {0: (0, 0, 3440, 1440), 1: (3440, 0, 1920, 1200)}
for f in d:
    im = Image.open(w + '/Desktop/' + f).convert('RGB')
    mon = 1 if ' (2)' in f else 0
    x, y, W, H = geo[mon]
    diff = ImageChops.difference(im, full.crop((x, y, x + W, y + H))).getbbox() if im.size == (W, H) else 'size'
    print(f, im.size, 'monitor', mon, 'identical to clean stage' if diff is None else 'DIFF ' + str(diff))
PY
mkdir -p $WORK/T2; mv $WORK/Desktop/* $WORK/T2/
echo "== T3 popup menu open (quick settings), then Ctrl+Shift+3"
GS show-thumbnail false; nap 0.3
Ev "Main.panel.statusArea.quickSettings.menu.open(); 'ok'"; nap 1
echo "menu open=$(Ev 'String(Main.panel.statusArea.quickSettings.menu.isOpen)') $(grab_state)"
E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 2
echo "files=$(nfiles)"; newest 2
echo "== T4 popup menu open, Ctrl+Shift+4 drag"
Ev "Main.panel.statusArea.quickSettings.menu.open(); 'ok'" >/dev/null; nap 1
echo "menu open=$(Ev 'String(Main.panel.statusArea.quickSettings.menu.isOpen)')"
sel_start 100 300; echo "overlay=$(overlay_present)"; E "__btn(true)" >/dev/null; drag_to 200,350 300,400; E "__btn(false)" >/dev/null; nap 1.5
echo "files=$(nfiles) overlay=$(overlay_present) $(grab_state) menu open=$(Ev 'String(Main.panel.statusArea.quickSettings.menu.isOpen)')"; newest 1
