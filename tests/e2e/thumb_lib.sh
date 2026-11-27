# Helpers for the thumbnail e2e tests (sourced after lib.sh).
GS() { GSETTINGS_SCHEMA_DIR=$MACSHOT_ROOT/extension/schemas gsettings "$@"; }
APPCALL() { gdbus call --session -d io.github.fineanmol.Macshot -o /io/github/fineanmol/Macshot -m io.github.fineanmol.Macshot.$1 "${@:2}"; }
has_app() { gdbus call --session -d org.freedesktop.DBus -o /org/freedesktop/DBus -m org.freedesktop.DBus.NameHasOwner io.github.fineanmol.Macshot | grep -q true && echo yes || echo no; }
# mkpng PATH W H R G B : solid PNG
mkpng() { python3 -c "
import sys,gi; gi.require_version('GdkPixbuf','2.0'); from gi.repository import GdkPixbuf
p=GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, int(sys.argv[2]), int(sys.argv[3]))
p.fill((int(sys.argv[4])<<24)|(int(sys.argv[5])<<16)|(int(sys.argv[6])<<8)|0xff); p.savev(sys.argv[1],'png',[],[])" "$@"; }
# show_thumb NAME W H MONITOR : temp file in rt/macshot, final in Desktop
show_thumb() { mkdir -p $XDG_RUNTIME_DIR/macshot; mkpng $XDG_RUNTIME_DIR/macshot/$1.png $2 $3 200 60 60; APPCALL ShowThumbnail "$XDG_RUNTIME_DIR/macshot/$1.png" "$WORK/Desktop/$1.png" $4; }
# window list: wm_class,title,x,y,w,h
wins() { E "global.get_window_actors().map(a=>{const w=a.meta_window; const r=w.get_frame_rect(); return [w.get_wm_class(), w.get_title(), r.x,r.y,r.width,r.height, w.is_hidden()].join(',')}).join(' | ')"; }
# card centre of thumbnail window TITLE -> "x y" (empty if not found)
thumb_center() { E "(()=>{const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title()==='$1'); if(!w) return ''; const r=w.get_frame_rect(); return (r.x+r.width/2)+' '+(r.y+r.height/2)})()" | sed -E "s/^\(true, '\"?//; s/\"?'\)$//"; }
focus_title() { E "global.display.focus_window ? global.display.focus_window.get_title() : 'none'"; }
# shot NAME : screenshot of the whole stage into $WORK/NAME.png
shot() { E "(()=>{const f=Gio.File.new_for_path('$WORK/$1.png'); const s=f.replace(null,false,Gio.FileCreateFlags.NONE,null); new Shell.Screenshot().screenshot(false, s).then(()=>s.close(null)).catch(e=>log('shot '+e)); return 'ok'})()" >/dev/null; nap 0.7; }
# shot_area NAME X Y W H
shot_area() { E "(()=>{const f=Gio.File.new_for_path('$WORK/$1.png'); const s=f.replace(null,false,Gio.FileCreateFlags.NONE,null); new Shell.Screenshot().screenshot_area($2,$3,$4,$5, s).then(()=>s.close(null)).catch(e=>log('shot '+e)); return 'ok'})()" >/dev/null; nap 0.7; }
setup_input_extra() { for i in 1 2 3 4 5 6 7 8 9 10; do E "Main.overview.visible" | grep -q false && break; E "Main.overview.hide(); 'ok'" >/dev/null; nap 0.5; done; echo "overview: $(E Main.overview.visible)"; for p in 10,10 20,20 100,100; do E "__move($p)" >/dev/null; nap 0.1; done; E "globalThis.__btn3 = (down) => __ptr.notify_button(__t(), Clutter.BUTTON_SECONDARY, down ? Clutter.ButtonState.PRESSED : Clutter.ButtonState.RELEASED); 'ok'" >/dev/null; }
exists() { [ -e "$1" ] && echo "exists" || echo "missing"; }
check() { if [ "$2" = "$3" ]; then echo "PASS $1"; else echo "FAIL $1 (got '$2', want '$3')"; fi; }
# wait_thumb TITLE : wait (up to ~8 s) until the thumbnail window exists and has stopped moving
# (the extension places it after it maps); then prints nothing and returns.
wait_thumb() { local prev="" cur; for i in $(seq 1 40); do cur=$(thumb_center $1); if [ -n "$cur" ] && [ "$cur" = "$prev" ]; then return 0; fi; prev=$cur; nap 0.2; done; echo "WARN: $1 not settled ($cur)"; }
