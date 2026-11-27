# Reviewer integration: the real Toolbar driving the real Recorder (private PipeWire), plus
# cleanup checks (zenity killed when the toolbar closes, ⌘⇧5-while-recording stops, timer +
# record, stale-press regression).
source $HARNESS/lib.sh; source $HARNESS/core_lib.sh; source $HARNESS/rec_lib.sh; source $HARNESS/tb_lib.sh
setup_input >/dev/null; no_hot_corners; wait_ready
GS show-thumbnail false; GS sound false; nap 0.3
pw_start
rec_new
TB_MOD="file://$MACSHOT_ROOT/extension/toolbar.js"
# Same module URL family as rec_new (repo path), so Toolbar and Recorder share imports.
Ev "globalThis.__tbReady='pending'; import('$TB_MOD').then(m=>{ globalThis.__tbm=m; const ext=Main.extensionManager.lookup('macshot@fineanmol').stateObj; globalThis.__tbClosed=0; globalThis.__tb=new m.Toolbar({extension: ext, settings: ext.macshotSettings, capturer: ext.capturer, recorder: __rec, onClosed: ()=>{__tbClosed++;}}); globalThis.__tbReady='ok'; }).catch(e=>{globalThis.__tbReady='ERR '+e+' '+e.stack}); 'ok'" >/dev/null
for i in $(seq 1 20); do r=$(Ev "String(globalThis.__tbReady)"); [ "$r" != pending ] && break; nap 0.2; done; echo "toolbar: $r"
rst() { Ev "JSON.stringify({state: __rec.state, button: !!__rec.stopButton, log: __recLog, err: String(__rec.lastError)})"; }

echo "== I1 record selected portion through the toolbar (Enter), stop with ⌘⇧5 (open())"
E "__move(1000,600)" >/dev/null; nap 0.2
Ev "__tb.open(); __tb._setMode('record-selection'); __tb._session.sel={monitorIndex:1, rect:{x:3600,y:200,width:641,height:401}}; __tb._updateSelectionVisuals(); 'ok'" >/dev/null
E "__key(['Return'])" >/dev/null
for i in $(seq 1 40); do nap 0.25; [ "$(Ev 'String(__rec.state)')" = recording ] && break; done
echo "after Enter: $(rst) $(tb_state)"
nap 2.5
echo "open() while recording -> $(Ev 'String(__tb.open())')"
for i in $(seq 1 40); do nap 0.25; [ "$(Ev 'String(__rec.state)')" = idle ] && break; done
echo "after stop: $(rst) $(tb_state)"
for f in "$WORK"/Desktop/*.webm; do echo "$(basename "$f"): $(probe "$f")"; done

echo "== I2 record entire screen: click display 1, with a 5 s timer"
GS timer 5; nap 0.2
Ev "__recLog.length=0; __tb.open(); __tb._setMode('record-screen'); 'ok'" >/dev/null; nap 0.3
click_at 4400 600
nap 1.5
echo "countdown up: $(actor_rect macshotCountdown) state=$(Ev 'String(__rec.state)')"
for i in $(seq 1 40); do nap 0.25; [ "$(Ev 'String(__rec.state)')" = recording ] && break; done
echo "after timer: $(rst)"
nap 2
Ev "__rec.stopButton && 'button ok'"
rec_call 'stop()'
GS timer 0
ls -1 "$WORK/Desktop"; for f in "$WORK"/Desktop/*.webm; do echo "$(basename "$f"): $(probe "$f")"; done

echo "== I3 starting while busy reports, doesn't crash"
rec_call 'start({monitor:0})' >/dev/null
for i in $(seq 1 20); do nap 0.2; [ "$(Ev 'String(__rec.state)')" = recording ] && break; done
Ev "__tb._session=null; String(__tb.open())" # recording -> open() stops instead
for i in $(seq 1 40); do nap 0.25; [ "$(Ev 'String(__rec.state)')" = idle ] && break; done
echo "state: $(Ev 'String(__rec.state)') files: $(ls "$WORK/Desktop" | wc -l)"

echo "== I4 stale press: press on display, release on bar, then press bar/release display must not capture"
Ev "__tb.open(); __tb._setMode('capture-screen'); 'ok'" >/dev/null; nap 0.3
n0=$(ls "$WORK/Desktop" | wc -l)
c=$(actor_center macshotOptions); bx=${c%,*}; by=${c#*,}
E "__move(1000,400)" >/dev/null; nap 0.1; E "__btn(true)" >/dev/null; nap 0.1; E "__move($((bx-60)),$by)" >/dev/null; nap 0.1; E "__move($bx,$by)" >/dev/null; nap 0.1; E "__btn(false)" >/dev/null; nap 0.3
E "__move($bx,$by)" >/dev/null; nap 0.1; E "__btn(true)" >/dev/null; nap 0.1; E "__move(1000,400)" >/dev/null; nap 0.1; E "__btn(false)" >/dev/null; nap 1
echo "files added: $(( $(ls "$WORK/Desktop" | wc -l)-n0 )) (expect 0) $(tb_state)"
Ev "__tb.close(); 'ok'" >/dev/null

echo "== I5 Other Location… then close(): the zenity child goes away"
Ev "__tb.open(); __tb._setMode('capture-selection'); __tb._chooseOtherLocation(); 'ok'" >/dev/null
for i in $(seq 1 20); do nap 0.5; Ev "global.get_window_actors().map(a=>a.meta_window.get_title()).join('|')" | grep -q 'Choose a Folder' && break; done
zp() { for p in $(pgrep -f 'zenity --file-selection'); do grep -qz "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR" /proc/$p/environ 2>/dev/null && echo -n "$p "; done; }
echo "zenity (ours) before close: [$(zp)] $(tb_state)"
Ev "__tb.close(); 'ok'" >/dev/null; nap 1.5
echo "zenity (ours) after close: [$(zp)] $(tb_state) location=$(GG location)"

echo "== I6 destroy toolbar + recorder: nothing left"
Ev "__tb.destroy(); __rec.destroy(); 'ok'" >/dev/null; nap 0.5
echo "$(grab_state) statusArea=$(Ev "String(!!Main.panel.statusArea['macshot-recording'])") uiGroup=$(uichildren)"
echo "== warnings"; warns
grep -i "JS ERROR\|Gjs-CRITICAL" $WORK/shell.log | head
pw_stop
