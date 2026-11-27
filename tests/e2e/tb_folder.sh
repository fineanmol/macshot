# ⌘⇧5 toolbar: window mode hand-off and Other Location… through zenity.
source $HARNESS/lib.sh
source $HARNESS/core_lib.sh
source $HARNESS/tb_lib.sh
setup_input >/dev/null
no_hot_corners
wait_ready
GS show-thumbnail false; GS sound false; nap 0.3
tb_load
E "__move(1000,600)" >/dev/null
echo "== W1 window mode: picker opens, Space returns to toolbar (selection), Esc closes"
tb_open >/dev/null; click_actor macshotMode-capture-window; nap 0.6
echo "picker: $(Ev "String(Main.uiGroup.get_children().some(c=>c.name==='macshotWindowPicker'))") $(tb_state)"
E "__key(['space'])" >/dev/null; nap 0.8
echo "after Space: $(tb_state)"
click_actor macshotMode-capture-window; nap 0.6; E "__key(['Escape'])" >/dev/null; nap 0.5
echo "after Esc: picker=$(Ev "String(Main.uiGroup.get_children().some(c=>c.name==='macshotWindowPicker'))") $(tb_state)"

echo "== F1 Other Location… shows the folder dialog (zenity); cancel keeps everything"
GS toolbar-mode capture-selection
tb_open >/dev/null; click_actor macshotOptions; click_actor macshotMenu-save-other
for i in $(seq 1 20); do nap 0.5; Ev "global.get_window_actors().map(a=>a.meta_window.get_title()).join('|')" | grep -q 'Choose a Folder' && break; done
nap 1; echo "dialog up: $(Ev "global.get_window_actors().map(a=>a.meta_window.get_title()).join('|')") while choosing: $(tb_state)"
Ev "const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title()==='Choose a Folder'); w.delete(global.get_current_time()); 'ok'"; nap 1.5
echo "after cancel: location=$(GG location) $(tb_state)"
E "__key(['Escape'])" >/dev/null; nap 0.3
echo "== F2 Other Location… with a chosen folder (picker injected: GTK returns no URI headless)"
mkdir -p "$WORK/Other/Shots"
Ev "const ext=Main.extensionManager.lookup('macshot@fineanmol').stateObj; __tb.destroy(); globalThis.__tb=new __tbm.Toolbar({extension: ext, settings: ext.macshotSettings, capturer: ext.capturer, recorder: __fakeRec, onClosed: ()=>{__tbClosed++;}, folderPicker: async cur => { globalThis.__pickCur=cur; return '$WORK/Other/Shots'; }}); 'ok'"
tb_open >/dev/null; click_actor macshotOptions; click_actor macshotMenu-save-other; nap 0.8
echo "after choose: picker got current=$(Ev 'String(__pickCur)') location=$(GG location) save-target=$(GG save-target) recent=$(GG recent-locations) $(tb_state)"
click_actor macshotOptions >/dev/null; Ev "__tb.menuModel()[0].items.map(i=>(i.checked?'*':'')+i.label).join(', ')"
click_actor macshotOptions >/dev/null
n0=$(ls $WORK/Other/Shots | wc -l); E "__key(['Return'])" >/dev/null; nap 1.5
echo "capture into chosen folder: +$(( $(ls $WORK/Other/Shots | wc -l)-n0 ))"
echo "final $(tb_state) $(grab_state)"
grep -i "JS ERROR\|macshot:" $WORK/shell.log | grep -iv "thumbnail placer" | head -20
