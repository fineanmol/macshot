# Regression: both ⌘⇧3 thumbnails end up bottom-right of their own monitor (visible card 16 px
# from the edges; the window adds a 14 px transparent shadow margin around the card) and
# stay there (mutter used to move the monitor-0 one back to the work area's top-left after map).
source $HARNESS/lib.sh
source $HARNESS/core_lib.sh
setup_input >/dev/null
wait_ready
GS show-thumbnail true; GS thumbnail-timeout 8; GS sound false; nap 0.3
for round in 1 2 3; do
  E "__key(['Control_L','Shift_L','3'])" >/dev/null
  for i in $(seq 1 30); do n=$(Ev "String(global.get_window_actors().filter(a=>a.meta_window.get_title()?.startsWith('macshot-thumbnail-')).length)"); [ "$n" -ge 2 ] && break; nap 0.3; done
  nap 2
  Ev "global.get_window_actors().map(a=>a.meta_window).filter(w=>w.get_title()?.startsWith('macshot-thumbnail-')).map(w=>{const r=w.get_frame_rect(); const m=w.get_monitor(); const wa=w.get_work_area_for_monitor(m); const SM=14; const ok=(r.x+r.width-SM===wa.x+wa.width-16)&&(r.y+r.height-SM===wa.y+wa.height-16); return (ok?'PASS':'FAIL')+' round $round '+w.get_title()+' mon'+m+' '+r.x+','+r.y+' '+r.width+'x'+r.height;}).join(String.fromCharCode(10))"
  E "__key(['Control_L','Shift_L','3'])" >/dev/null; nap 0.5   # commits this pair (and takes the next)
  for i in $(seq 1 30); do n=$(Ev "String(global.get_window_actors().filter(a=>a.meta_window.get_title()?.startsWith('macshot-thumbnail-')).length)"); [ "$n" -ge 2 ] && break; nap 0.3; done
  gdbus call --session -d io.github.fineanmol.Macshot -o /io/github/fineanmol/Macshot -m io.github.fineanmol.Macshot.CommitPending >/dev/null; nap 1
done
echo "files=$(nfiles)"
