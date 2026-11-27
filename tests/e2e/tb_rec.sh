# ⌘⇧5 toolbar with the real recorder.js (Record Selected Portion), and Save to Preview.
# Note: the isolated session has no PipeWire, so the recorder is expected to fail to start;
# this checks the toolbar's hand-off and error path.
source $HARNESS/lib.sh
source $HARNESS/core_lib.sh
source $HARNESS/tb_lib.sh
setup_input >/dev/null
no_hot_corners
wait_ready
GS show-thumbnail false; GS sound false; nap 0.3
tb_load
Ev "const ext=Main.extensionManager.lookup('macshot@fineanmol').stateObj; __tb.destroy(); globalThis.__tb=new __tbm.Toolbar({extension: ext, settings: ext.macshotSettings, capturer: ext.capturer, onClosed: ()=>{__tbClosed++;}}); 'ok'"
# Since the wiring, the toolbar uses the extension's Recorder (extension.recorder).
Ev "globalThis.__R=()=>__tb._recorder ?? Main.extensionManager.lookup('macshot@fineanmol').stateObj.recorder; 'ok'" >/dev/null
E "__move(1000,600)" >/dev/null
GS last-selection "[0, 300, 300, 640, 360]"; GS toolbar-mode record-selection
echo "== R1 Record Selected Portion with the real Recorder"
tb_open >/dev/null; E "__key(['Return'])" >/dev/null
for i in $(seq 1 20); do nap 0.5; [ "$(Ev 'String(__R()?.isRecording)')" = true ] && break; done
echo "recording=$(Ev 'String(__R()?.isRecording)') state=$(Ev 'String(__R()?.state)') err=$(Ev 'String(__R()?.lastError)')"
nap 2.5
echo "== R2 ⌘⇧5 (open) while recording stops it"
echo "open() -> $(tb_open)"
for i in $(seq 1 20); do nap 0.5; [ "$(Ev 'String(__R()?.state)')" = idle ] && break; done
echo "state=$(Ev 'String(__R()?.state)')"; nap 1; ls -la $WORK/Desktop
echo "== R3 Save to Preview"
Ev "__tb.close(); 'ok'" >/dev/null
GS save-target preview; GS toolbar-mode capture-selection
tb_open >/dev/null; E "__key(['Return'])" >/dev/null
for i in $(seq 1 30); do nap 0.5; t=$(Ev "global.get_window_actors().map(a=>a.meta_window.get_title()).join(' | ')"); echo "$t" | grep -q Markup && break; done
echo "windows: $t"; ls -R $WORK/rt/macshot | head
grep -i "JS ERROR\|macshot:" $WORK/shell.log | grep -iv "thumbnail placer" | head -20
