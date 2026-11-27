# Helpers for tb_*.sh (⌘⇧5 toolbar). Source after $HARNESS/lib.sh and $HARNESS/core_lib.sh.
# extension.js owns its own Toolbar (ext.toolbar, opened by Ctrl+Shift+5; see wire_*.sh). These
# helpers build a second, test-driven Toolbar: tb_load imports extension/toolbar.js from the
# enabled extension's own directory (same module graph) and builds a Toolbar around the live
# capturer, with a fake recorder that logs start/stop calls into globalThis.__rec.

tb_load() {
  Ev "globalThis.__tbReady='pending'; globalThis.__rec=[];
const ext=Main.extensionManager.lookup('macshot@fineanmol').stateObj;
import('file://'+Main.extensionManager.lookup('macshot@fineanmol').path+'/toolbar.js').then(m=>{
  globalThis.__tbm=m;
  globalThis.__fakeRec={isRecording:false, start: async o=>{__rec.push('start '+JSON.stringify(o)); __fakeRec.isRecording=true;}, stop: async()=>{__rec.push('stop'); __fakeRec.isRecording=false;}, destroy(){}};
  globalThis.__tbClosed=0;
  globalThis.__tb=new m.Toolbar({extension: ext, settings: ext.macshotSettings, capturer: ext.capturer, recorder: __fakeRec, onClosed: ()=>{__tbClosed++;}});
  globalThis.__tbReady='ok';
}).catch(e=>{globalThis.__tbReady='ERR '+e+' '+e.stack;}); 'ok'" >/dev/null
  for i in $(seq 1 20); do r=$(Ev "String(globalThis.__tbReady)"); [ "$r" != pending ] && break; nap 0.2; done
  echo "tb_load: $r"
}
tb_open() { Ev "String(__tb.open())"; nap 0.4; }
tb_state() { Ev "JSON.stringify({open: __tb.isOpen, active: __tb.active, mode: __tb.mode, sel: __tb.selection, modal: Main.modalCount, closed: __tbClosed})"; }
# centre of a named actor inside the toolbar overlay (or the stage): "x,y"
actor_center() { Ev "(()=>{ const find=(a,n)=>{ if(a.name===n) return a; for(const c of a.get_children()){const r=find(c,n); if(r) return r;} return null; }; const a=find(global.stage,'$1'); if(!a||!a.is_mapped()) return 'none'; const [x,y]=a.get_transformed_position(); const [w,h]=a.get_transformed_size(); return Math.round(x+w/2)+','+Math.round(y+h/2); })()"; }
actor_rect() { Ev "(()=>{ const find=(a,n)=>{ if(a.name===n) return a; for(const c of a.get_children()){const r=find(c,n); if(r) return r;} return null; }; const a=find(global.stage,'$1'); if(!a||!a.is_mapped()) return 'none'; const [x,y]=a.get_transformed_position(); const [w,h]=a.get_transformed_size(); return [x,y,w,h].map(Math.round).join(','); })()"; }
click_at() { E "__move($1,$2)" >/dev/null; nap 0.15; E "__btn(true)" >/dev/null; nap 0.08; E "__btn(false)" >/dev/null; nap 0.3; }
click_actor() { c=$(actor_center "$1"); if [ "$c" = none ]; then echo "click_actor $1: not found"; return 1; fi; click_at ${c%,*} ${c#*,}; }
drag() { # drag x1 y1 x2 y2
  E "__move($1,$2)" >/dev/null; nap 0.15; E "__btn(true)" >/dev/null; nap 0.1
  local mx=$(( ($1+$3)/2 )) my=$(( ($2+$4)/2 ))
  E "__move($mx,$my)" >/dev/null; nap 0.1; E "__move($3,$4)" >/dev/null; nap 0.15; E "__btn(false)" >/dev/null; nap 0.3; }
GG() { env GSETTINGS_SCHEMA_DIR=$MACSHOT_ROOT/extension/schemas gsettings get org.gnome.shell.extensions.macshot "$@"; }
