# Recorder e2e: repeated start/stop cycles (no hang, no leaked UI), mic listing, ring look.
source $HARNESS/lib.sh; source $HARNESS/core_lib.sh; source $HARNESS/rec_lib.sh
setup_input >/dev/null; wait_ready; no_hot_corners
pw_start; pattern_on >/dev/null; rec_new
GS show-thumbnail false; GS show-clicks true
pactl load-module module-null-sink sink_name=macshot_vsink >/dev/null 2>&1
for n in 1 2 3 4 5 6; do
  case $n in 1|4) a='{monitor:0}';; 2|5) a='{monitor:1}';; *) a='{rect:{x:200,y:300,w:640,h:480}}';; esac
  t0=$(date +%s.%N); rec_call "start($a)" 200 | sed 's/ \/tmp.*//'; t1=$(date +%s.%N)
  E "__move($((300+n*50)),$((400+n*30)))" >/dev/null; nap 0.1; E "__btn(true)" >/dev/null; nap 0.08; E "__btn(false)" >/dev/null
  [ $n = 3 ] && { nap 0.15; stage_shot ring.png; }
  nap 1; rec_call 'stop()' | sed 's/ \/tmp.*//'
  printf "cycle %s start=%.2fs " $n $(echo "$t1 - $t0" | bc); probe "$(ls -1t $WORK/Desktop/*.webm | head -1)"
done
echo "files: $(ls -1 $WORK/Desktop | wc -l); statusArea: $(Ev "String(!!Main.panel.statusArea['macshot-recording'])"); stage rings left: $(Ev "String(global.stage.get_children().filter(c=>c.style?.includes?.('border-radius: 26px')).length)")"
echo "microphones: $(Ev "globalThis.__mics='pending'; __recMod.listMicrophones().then(l=>globalThis.__mics=JSON.stringify(l)); 'ok'" >/dev/null; nap 1; Ev 'String(__mics)')"
echo "warnings: $(warns)"
pw_stop
