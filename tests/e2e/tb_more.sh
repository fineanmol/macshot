# ⌘⇧5 toolbar: Options menu effects, timer + countdown, Save to clipboard/preview, recording
# (fake recorder), window mode, createCaptureView for ⌘⇧3/4, Save to Preview.
source $HARNESS/lib.sh
source $HARNESS/core_lib.sh
source $HARNESS/tb_lib.sh
setup_input >/dev/null
no_hot_corners
wait_ready
GS show-thumbnail false; GS sound false; nap 0.3
pattern_on >/dev/null; nap 0.4
tb_load
E "__move(1000,600)" >/dev/null
GS last-selection "[0, 300, 300, 400, 200]"

echo "== M1 Save to Clipboard via the menu; capture goes to the clipboard, no file"
tb_open >/dev/null; click_actor macshotOptions; click_actor macshotMenu-save-clipboard
echo "save-target=$(GG save-target) menu=$(actor_rect macshotToolbarMenu) $(tb_state)"
clip_reset; n0=$(nfiles); click_actor macshotAction; nap 1.5
echo "files+$(( $(nfiles)-n0 )) clip: $(clip_check)"

echo "== M2 Save to Documents then Desktop (location)"
tb_open >/dev/null; click_actor macshotOptions; click_actor macshotMenu-save-documents
echo "save-target=$(GG save-target) location=$(GG location)"
click_actor macshotOptions; Ev "__tb.menuModel()[0].items.map(i=>(i.checked?'*':'')+i.label).join(', ')"
click_actor macshotMenu-save-desktop; echo "location=$(GG location)"
GS location "$WORK/Desktop"; GS save-target file

echo "== M3 toggles and timer through the menu"
click_actor macshotOptions; click_actor macshotMenu-toggle-show-cursor; echo "show-cursor=$(GG show-cursor)"
click_actor macshotOptions; click_actor macshotMenu-toggle-show-cursor; echo "show-cursor=$(GG show-cursor)"
click_actor macshotOptions; click_actor macshotMenu-toggle-show-thumbnail; echo "show-thumbnail=$(GG show-thumbnail)"
GS show-thumbnail false
click_actor macshotOptions; click_actor macshotMenu-timer-5; echo "timer=$(GG timer)"

echo "== M4 timer 5s: countdown, then capture"
n0=$(nfiles); E "__key(['Return'])" >/dev/null; nap 1.2
echo "countdown: $(actor_rect macshotCountdown) text=$(Ev "(()=>{const f=(a)=>{if(a.name==='macshotCountdown')return a;for(const c of a.get_children()){const r=f(c);if(r)return r;}return null};return f(global.stage)?.child?.text??'none'})()") files+$(( $(nfiles)-n0 ))"
stage_shot tb_countdown.png
nap 3; echo "at ~4s files+$(( $(nfiles)-n0 ))"; nap 2.5
echo "after: files+$(( $(nfiles)-n0 )) countdown=$(actor_rect macshotCountdown)"; newest 1

echo "== M5 cancel a countdown by clicking it"
tb_open >/dev/null; n0=$(nfiles); E "__key(['Return'])" >/dev/null; nap 1.2
click_actor macshotCountdown; nap 5
echo "after cancel: files+$(( $(nfiles)-n0 )) countdown=$(actor_rect macshotCountdown)"
GS timer 0

echo "== M6 record selected portion (fake recorder) + microphone menu"
tb_open >/dev/null; click_actor macshotMode-record-selection
echo "action label: $(Ev "__tb._actionButton.child.text")"
click_actor macshotOptions; Ev "__tb.menuModel().map(s=>s.title+': '+s.items.map(i=>(i.checked?'*':'')+i.label).join('/')).join(' || ')"
stage_shot tb_recmenu.png
click_actor macshotMenu-toggle-show-clicks; echo "show-clicks=$(GG show-clicks)"
E "__key(['Return'])" >/dev/null; nap 1
echo "rec: $(Ev "__rec.join(' ; ')") $(tb_state)"
echo "== M7 ⌘⇧5 while recording stops it"
echo "open() -> $(tb_open) rec: $(Ev "__rec.join(' ; ')")"
echo "== M8 record entire screen by clicking monitor 1"
tb_open >/dev/null; click_actor macshotMode-record-screen; click_at 4000 400; nap 0.8
echo "rec: $(Ev "__rec.join(' ; ')") $(tb_state)"

Ev "__fakeRec.isRecording=false; 'ok'" >/dev/null
echo "== M9 window mode: picker opens, Space returns to toolbar (selection), Esc closes"
E "__move(1000,600)" >/dev/null; tb_open >/dev/null; click_actor macshotMode-capture-window; nap 0.6
echo "picker: $(Ev "String(Main.uiGroup.get_children().some(c=>c.name==='macshotWindowPicker'))") $(tb_state)"
E "__key(['space'])" >/dev/null; nap 0.8
echo "after Space: $(tb_state)"
click_actor macshotMode-capture-window; nap 0.6; E "__key(['Escape'])" >/dev/null; nap 0.5
echo "after Esc: picker=$(Ev "String(Main.uiGroup.get_children().some(c=>c.name==='macshotWindowPicker'))") $(tb_state)"
echo "== M10 window mode: click the top bar captures it via the picker"
tb_open >/dev/null; click_actor macshotMode-capture-window; nap 0.6
n0=$(nfiles); click_at 1700 8; nap 2
echo "files+$(( $(nfiles)-n0 )) $(tb_state)"; newest 1

echo "== M11 createCaptureView (⌘⇧3/⌘⇧4 wiring): timer + clipboard target + cursor"
Ev "const ext=Main.extensionManager.lookup('macshot@fineanmol').stateObj; globalThis.__view=__tbm.createCaptureView(ext.capturer, ext.macshotSettings); 'ok'"
GS timer 5; n0=$(nfiles)
Ev "globalThis.__vr='pending'; __view.captureScreens({}).then(r=>__vr=JSON.stringify(r)).catch(e=>__vr='ERR '+e); 'ok'"
nap 1; echo "countdown during ⌘⇧3: $(actor_rect macshotCountdown) files+$(( $(nfiles)-n0 ))"; nap 6
echo "result: $(Ev "String(__vr)") files+$(( $(nfiles)-n0 ))"
GS timer 0; GS save-target clipboard; clip_reset; n0=$(nfiles)
Ev "globalThis.__vr='pending'; __view.captureArea(100,100,321,123,{}).then(r=>__vr=String(r)).catch(e=>__vr='ERR '+e); 'ok'"; nap 1.5
echo "captureArea w/ clipboard target: $(Ev "String(__vr)") files+$(( $(nfiles)-n0 )) clip: $(clip_check)"
GS save-target file; GS show-cursor true; n0=$(nfiles)
Ev "globalThis.__vr='pending'; __view.captureArea(990,590,60,60,{}).then(r=>__vr=String(r)).catch(e=>__vr='ERR '+e); 'ok'"; nap 1.5
echo "captureArea w/ cursor: files+$(( $(nfiles)-n0 ))"; f=$(ls -1t $WORK/Desktop | head -1); cp "$WORK/Desktop/$f" $WORK/cursor_cap.png
GS show-cursor false

echo "== M12 Save to Preview opens Markup"
GS save-target preview
Ev "globalThis.__vr='pending'; __view.captureArea(100,100,300,200,{}).then(r=>__vr=String(r)).catch(e=>__vr='ERR '+e); 'ok'"
for i in $(seq 1 30); do nap 0.5; t=$(Ev "global.get_window_actors().map(a=>a.meta_window.get_title()).join(' | ')"); echo "$t" | grep -q Markup && break; done
echo "preview: $(Ev "String(__vr)") windows: $t"
GS save-target file

E "__key(['Escape'])" >/dev/null; nap 0.3
echo "final: $(tb_state) $(grab_state)"
grep -i "JS ERROR\|macshot:" $WORK/shell.log | grep -iv "thumbnail placer" | head -20
