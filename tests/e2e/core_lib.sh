# Shared helpers for the core_*.sh e2e scripts (sourced after $HARNESS/lib.sh).
GS() { env GSETTINGS_SCHEMA_DIR=$MACSHOT_ROOT/extension/schemas gsettings set org.gnome.shell.extensions.macshot "$@"; }
# Ev "js": eval and print only the returned value (unquoted).
Ev() { E "$1" | python3 -c "import sys,ast,json; o=sys.stdin.read().strip(); t=ast.literal_eval(o.replace('(true,','(True,').replace('(false,','(False,')) if o else (False,''); v=t[1] if len(t)>1 else ''; 
try: v=json.loads(v)
except Exception: pass
print(v if t[0] else 'EVAL-FAILED '+str(v))"; }
# Keybindings only fire once Main.actionMode leaves NONE (startup-complete).
# Leave the startup overview too, so Main.modalCount starts at 0.
wait_ready() {
  for i in $(seq 1 50); do [ "$(Ev 'String(Main.layoutManager._startingUp)')" = false ] && break; nap 0.2; done
  Ev "Main.overview.hide(); 'ok'" >/dev/null; nap 1.5
  echo "ready: actionMode=$(Ev 'String(Main.actionMode)') modal=$(Ev 'String(Main.modalCount)') monitors=$(Ev 'JSON.stringify(Main.layoutManager.monitors.map(m=>[m.x,m.y,m.width,m.height]))') primary=$(Ev 'String(Main.layoutManager.primaryIndex)')"
}
nfiles() { ls -1 "$WORK/Desktop" | wc -l; }
# size of newest N files: prints "name WxH" lines
newest() { ls -1t "$WORK/Desktop" | head -${1:-1} | while read f; do python3 -c "import struct,sys;d=open(sys.argv[1],'rb').read(24);print(sys.argv[2], '%dx%d'%struct.unpack('>II',d[16:24]))" "$WORK/Desktop/$f" "$f"; done; }
overlay_present() { Ev "String(Main.uiGroup.get_children().some(c=>c.name==='macshotSelectionOverlay'))"; }
session_state() { Ev "const x=Main.extensionManager.lookup('macshot@fineanmol').stateObj; String(x._session ? x._session._state : 'none')"; }
grab_state() { Ev "'modal='+Main.modalCount+' grabActor='+(global.stage.get_grab_actor()?.name ?? global.stage.get_grab_actor())+' actionMode='+Main.actionMode"; }
uichildren() { Ev "String(Main.uiGroup.get_n_children())"; }
# clipboard: prints "mimetypes | WxH" of the image/png on the CLIPBOARD
clip_reset() { Ev "St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, 'empty'); 'ok'" >/dev/null; }
clip_check() {
  Ev "globalThis.__clip='pending'; const cb=St.Clipboard.get_default(); const mt=cb.get_mimetypes(St.ClipboardType.CLIPBOARD); cb.get_content(St.ClipboardType.CLIPBOARD,'image/png',(c,b)=>{ if(!b||b.get_size()<24){globalThis.__clip=mt.join(',')+' | none';return;} const a=b.toArray(); const dv=new DataView(a.buffer,a.byteOffset); globalThis.__clip=mt.join(',')+' | '+dv.getUint32(16)+'x'+dv.getUint32(20);}); 'ok'" >/dev/null
  nap 0.8; Ev "String(globalThis.__clip)"
}
# stage screenshot to $WORK/$1 (full stage, no cursor)
stage_shot() {
  Ev "globalThis.__shot='pending'; const f=Gio.File.new_for_path('$WORK/$1'); const s=f.replace(null,false,Gio.FileCreateFlags.NONE,null); new Shell.Screenshot().screenshot(false, s, (o,res)=>{ try{ o.screenshot_finish(res); s.close(null); globalThis.__shot='ok';}catch(e){globalThis.__shot='ERR '+e.message;} }); 'started'" >/dev/null
  for i in 1 2 3 4 5 6 7 8 9 10; do nap 0.3; r=$(Ev "String(globalThis.__shot)"); [ "$r" != pending ] && break; done; echo "stage_shot $1: $r"
}
sel_start() { E "__move($1,$2)" >/dev/null; nap 0.3; E "__key([$3'Control_L','Shift_L','4'])" >/dev/null; nap 0.8; }
drag_to() { for p in "$@"; do E "__move($p)" >/dev/null; nap 0.12; done; }
# no hot corners (absolute pointer jumps hit their barriers and open the overview)
no_hot_corners() { gsettings set org.gnome.desktop.interface enable-hot-corners false; nap 0.3; }
# A grid of coloured squares under everything, so captured content is position-unique.
pattern_on() { Ev "globalThis.__pat=new St.Widget({name:'corePattern',x:0,y:0,width:global.stage.width,height:global.stage.height}); for(let i=0;i<27;i++)for(let j=0;j<8;j++){const c=new St.Widget({x:i*200+37,y:j*180+23,width:90+(i*7%40),height:70+(j*11%50),style:'background-color: rgb('+((i*53)%256)+','+((j*97+i*29)%256)+','+((i*j*31+80)%256)+');'}); __pat.add_child(c);} global.window_group.insert_child_above(__pat, Main.layoutManager._backgroundGroup); 'ok'"; }
# save newest Desktop file as $WORK/cap_$1.png and a fresh stage shot as $WORK/full_$1.png
keep() { f=$(ls -1t "$WORK/Desktop" | head -1); [ -n "$f" ] && mv "$WORK/Desktop/$f" "$WORK/cap_$1.png"; stage_shot "full_$1.png" >/dev/null; }
# cmp_region TAG X Y W H : saved capture equals that region of the stage (exact pixels)
cmp_region() { python3 - "$WORK" "$@" <<'PY'
import sys
from PIL import Image, ImageChops
w, tag, x, y, W, H = sys.argv[1], sys.argv[2], *map(int, sys.argv[3:7])
try:
    cap = Image.open(f"{w}/cap_{tag}.png").convert('RGB')
except FileNotFoundError:
    print(f"{tag}: FAIL no capture"); sys.exit()
full = Image.open(f"{w}/full_{tag}.png").convert('RGB')
ok_size = cap.size == (W, H)
reg = full.crop((x, y, x + W, y + H))
diff = ImageChops.difference(cap, reg).getbbox() if ok_size else 'size'
print(f"{tag}: size={cap.size[0]}x{cap.size[1]} expected={W}x{H} content={'match' if diff is None else 'DIFF '+str(diff)} -> {'PASS' if ok_size and diff is None else 'FAIL'}")
PY
}
