# ⌘⇧3 (thumbnail off and on) and the ⌃ clipboard variants ⌘⌃⇧3 / ⌘⌃⇧4.
source $HARNESS/lib.sh
source $HARNESS/core_lib.sh
setup_input >/dev/null
no_hot_corners
wait_ready
GS show-thumbnail false; GS sound false; nap 0.5
echo "== S1 Ctrl+Shift+3, thumbnail off"
E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 2.5
echo "files=$(nfiles)"; newest 2
ls -1 "$WORK/Desktop" | sort | sed 's/^/  sorted: /'
echo "== S2 Ctrl+Shift+3 again within the same second-ish (collision naming)"
E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 2.5
echo "files=$(nfiles)"; ls -1 "$WORK/Desktop" | sort | sed 's/^/  /'
rm -f "$WORK"/Desktop/*
echo "== S3 Ctrl+Shift+3, thumbnail on (timeout 1s)"
GS show-thumbnail true; GS thumbnail-timeout 1; nap 0.5
E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 1.5
echo "files right after (deferred save expected small)=$(nfiles)"
Ev "global.get_window_actors().map(a=>{const w=a.meta_window; const r=w.get_frame_rect(); return [w.get_title(),r.x,r.y,r.width,r.height].join(',')}).join(' | ')"
for i in $(seq 1 20); do [ "$(nfiles)" -ge 2 ] && break; nap 0.5; done
echo "files=$(nfiles)"; newest 2
ls -1 "$WORK/Desktop" | sort | sed 's/^/  sorted: /'
nap 1.5
rm -f "$WORK"/Desktop/*
GS show-thumbnail false; nap 0.3
echo "== S4 Ctrl+Alt+Shift+3 clipboard"
clip_reset
E "__key(['Control_L','Alt_L','Shift_L','3'])" >/dev/null; nap 2
echo "files=$(nfiles)"; echo "clip: $(clip_check)"
echo "== S5 Ctrl+Alt+Shift+4 clipboard drag 3600,100 -> 3900,350 (monitor 1)"
clip_reset
sel_start 3600 100 "'Alt_L',"
echo "overlay=$(overlay_present) state=$(session_state)"
E "__btn(true)" >/dev/null; drag_to 3700,200 3800,300 3900,350; E "__btn(false)" >/dev/null; nap 1.5
echo "files=$(nfiles) overlay=$(overlay_present) $(grab_state)"; echo "clip: $(clip_check)"
echo "== S6 clipboard variant with thumbnail on: still no file"
GS show-thumbnail true; nap 0.3; clip_reset
E "__key(['Control_L','Alt_L','Shift_L','3'])" >/dev/null; nap 3
echo "files=$(nfiles)"; echo "clip: $(clip_check)"
