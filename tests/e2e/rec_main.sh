# Recorder e2e: full display, region, top-bar stop button, stop key, click rings, microphone,
# bad microphone fallback, thumbnail hand-off, clipboard target.
source $HARNESS/lib.sh; source $HARNESS/core_lib.sh; source $HARNESS/rec_lib.sh
setup_input >/dev/null; wait_ready; no_hot_corners
pw_start
pattern_on >/dev/null
rec_new
GS show-thumbnail false
GS show-clicks true
GS show-cursor true
UI() { Ev "JSON.stringify({state: __rec.state, button: !!Main.panel.statusArea['macshot-recording'], label: __rec.stopButton?.labelText ?? null, key: Main.wm._allowedKeybindings?.['stop-recording'] ?? null, clicks: __rec.clickCount})"; }

echo "== 1. full display 0 (3440x1440), clicks, stop via the top-bar button"
E "__move(1700,700)" >/dev/null
rec_call 'start({monitor:0})'
UI
nap 1; for p in "600,500" "1200,800"; do E "__move($p)" >/dev/null; nap 0.1; E "__btn(true)" >/dev/null; nap 0.08; E "__btn(false)" >/dev/null; nap 0.25; done
stage_shot rec1_ring.png
nap 1.6
UI
stage_shot rec1_panel.png
bx=$(Ev "const [x,y]=__rec.stopButton.get_transformed_position(); const [w,h]=__rec.stopButton.get_transformed_size(); Math.round(x+w/2)+','+Math.round(y+h/2)")
echo "stop button centre: $bx"
Ev "globalThis.__res='pending'; globalThis.__recLog=[]; 'ok'" >/dev/null
E "__move($bx)" >/dev/null; nap 0.2; E "__btn(true)" >/dev/null; nap 0.05; E "__btn(false)" >/dev/null
for i in $(seq 1 40); do nap 0.25; [ "$(Ev 'String(__rec.state)')" = idle ] && break; done
Ev "JSON.stringify(__recLog)"; UI
f=$(ls -1t $WORK/Desktop | head -1); echo "file: $f"; probe "$WORK/Desktop/$f"; mv "$WORK/Desktop/$f" $WORK/rec1.webm
ffmpeg -v error -i $WORK/rec1.webm -ss 1.3 -frames:v 1 -y $WORK/rec1_frame.png && echo "frame extracted"

echo "== 2. region on display 1, odd size 801x601 -> 800x600, stop via Ctrl+Alt+Escape"
GS show-clicks false
rec_call "start({rect:{x:3500,y:100,w:801,h:601}, monitor:1})"
UI
nap 3
E "__move(3700,400)" >/dev/null; nap 0.2
E "__key(['Control_L','Alt_L','Escape'])" >/dev/null
for i in $(seq 1 20); do nap 0.25; [ "$(Ev 'String(__rec.state)')" = idle ] && break; done
echo "after stop key: $(UI)"
if [ "$(Ev 'String(__rec.state)')" != idle ]; then echo "stop key did not stop; stopping via API"; rec_call 'stop()'; fi
f=$(ls -1t $WORK/Desktop | head -1); echo "file: $f"; probe "$WORK/Desktop/$f"; rm -f "$WORK/Desktop/$f"

echo "== 3. microphone (monitor of a private null sink)"
pactl load-module module-null-sink sink_name=macshot_vsink >/dev/null 2>&1; nap 0.5
pactl list short sources 2>&1 | head
GS microphone 'macshot_vsink.monitor'
rec_call 'start({monitor:1})' 200
nap 3
rec_call 'stop()'
f=$(ls -1t $WORK/Desktop | head -1); echo "file: $f"; probe "$WORK/Desktop/$f"; rm -f "$WORK/Desktop/$f"

echo "== 4. bad microphone falls back to video only"
GS microphone 'no_such_source'
rec_call 'start({monitor:1})' 200
nap 2
rec_call 'stop()'
f=$(ls -1t $WORK/Desktop | head -1); echo "file: $f"; probe "$WORK/Desktop/$f"; rm -f "$WORK/Desktop/$f"
GS microphone ''

echo "== 5. thumbnail on: hand-off to macshot-app ShowThumbnail"
GS show-thumbnail true
rec_call 'start({monitor:1})' 200
nap 2
rec_call 'stop()'
nap 1.5
ls -la $WORK/rt/macshot 2>&1 | tail -n +2
ls -1 $WORK/Desktop
E "global.get_window_actors().map(a=>a.meta_window.get_title()).join(' | ')"
stage_shot rec5_thumb.png
nap 7; echo "after thumbnail timeout:"; ls -1 $WORK/Desktop; for f in $WORK/Desktop/*.webm; do probe "$f"; done; rm -f $WORK/Desktop/*
GS show-thumbnail false

echo "== 6. save-target clipboard: file saved + text/uri-list on the clipboard"
GS save-target clipboard
rec_call 'start({monitor:1})' 200
nap 1.5
rec_call 'stop()'
Ev "globalThis.__clip='pending'; St.Clipboard.get_default().get_content(St.ClipboardType.CLIPBOARD,'text/uri-list',(c,b)=>{globalThis.__clip = b ? new TextDecoder().decode(b.toArray()).trim() : 'none'}); 'ok'" >/dev/null; nap 0.5
echo "clipboard: $(Ev 'String(__clip)')"; ls -1 $WORK/Desktop
GS save-target file

echo "== 7. destroy while recording still saves the file"
rec_call 'start({monitor:1})' 200
nap 1.5
Ev "__rec.destroy(); 'destroyed'"
for i in $(seq 1 20); do nap 0.25; n=$(ls -1 $WORK/Desktop | wc -l); [ "$n" -ge 2 ] && break; done
ls -1 $WORK/Desktop; UI
echo "== console warnings"; warns
echo "== errors in shell.log"
grep -iE "macshot|screencast|JS ERROR" $WORK/shell.log | grep -v "^$" | tail -20
pw_stop
