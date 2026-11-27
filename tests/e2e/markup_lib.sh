# Markup e2e helpers (sourced by markup_*.sh after lib.sh).
# Launches the Markup editor via a tiny Adw.Application on a test PNG in $WORK and maps image
# pixels to stage coordinates using a state file the launcher keeps up to date.
APP_DIR=$MACSHOT_ROOT/app

# mk_png PATH W H : white image with a 1px blue border and a grey grid every 100px
mk_png() {
python3 - "$@" <<'EOF'
import cairo, sys
p, w, h = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h); c = cairo.Context(s)
c.set_source_rgb(1, 1, 1); c.paint()
c.set_source_rgb(0.8, 0.8, 0.8); c.set_line_width(1)
for x in range(100, w, 100): c.move_to(x + .5, 0); c.line_to(x + .5, h)
for y in range(100, h, 100): c.move_to(0, y + .5); c.line_to(w, y + .5)
c.stroke()
c.set_source_rgb(0, 0, 1); c.rectangle(.5, .5, w - 1, h - 1); c.stroke()
s.write_to_png(p)
EOF
}

# launch PNG : start the editor (background); state in $WORK/state.json, result in $WORK/done.txt
launch() {
cat > $WORK/launch.py <<'EOF'
import json, os, sys
import gi
gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1')
from gi.repository import Adw, GLib, Gtk, Graphene
from macshot.markup import open_markup
from macshot.markup.window import MarkupWindow
WORK = os.environ['WORK']; path = sys.argv[1]
app = Adw.Application(application_id='io.github.fineanmol.MacshotMarkupTest')
st = {'win': None}

def on_done(saved):
    with open(os.path.join(WORK, 'done.txt'), 'a') as f:
        f.write('saved=%s\n' % saved)
    GLib.timeout_add(500, lambda: (app.quit(), False)[1])

def find(w, pred):
    if pred(w): return w
    c = w.get_first_child()
    while c is not None:
        r = find(c, pred)
        if r is not None: return r
        c = c.get_next_sibling()
    return None

def center(win, w):
    if w is None or not w.get_mapped(): return None
    ok, b = w.compute_bounds(win)
    if not ok: return None
    return [b.origin.x + b.size.width / 2, b.origin.y + b.size.height / 2]

def dump():
    win = st['win']
    if win is None: return True
    try:
        ok, p = win.area.compute_point(win, Graphene.Point().init(0, 0))
        t = win._current_transform()
        ed = win.editor
        dlg = find(win, lambda w: type(w).__name__ == 'AlertDialog' or isinstance(w, Adw.Dialog))
        tx = ed.doc.shapes[-1] if ed.doc.shapes and hasattr(ed.doc.shapes[-1], 'text') else None
        d = {'text': tx.text if tx is not None else None, 'editing_text': ed.editing_text,
             'title': win.get_title(), 'area': [p.x, p.y, win.area.get_width(), win.area.get_height()],
             't': [t.scale, t.ox, t.oy, t.src_x, t.src_y], 'cropping': ed.cropping,
             'crop': list(ed.crop.rect.as_tuple()) if ed.cropping else None,
             'out': list(ed.doc.output_rect.as_tuple()), 'dirty': ed.dirty, 'tool': ed.tool,
             'shapes': [type(s).__name__ for s in ed.doc.shapes],
             'can_undo': ed.history.can_undo, 'dialog': dlg is not None,
             'btn': {'crop': center(win, win.crop_btn), 'undo': center(win, win.undo_btn),
                     'revert': center(win, win.revert_btn),
                     'done': center(win, find(win, lambda w: isinstance(w, Gtk.Button) and w.get_label() == 'Done')),
                     'rotr': center(win, find(win, lambda w: isinstance(w, Gtk.Button) and w.get_icon_name() == 'object-rotate-right-symbolic')),
                     **{k: center(win, b) for k, b in win.tool_btns.items()}}}
        if dlg is not None:
            for lab in ('Cancel', 'Discard', 'Keep Edits'):
                b = find(dlg, lambda w: isinstance(w, Gtk.Button) and w.get_label() == lab)
                d['btn']['dlg_' + lab] = center(win, b)
        tmp = os.path.join(WORK, 'state.json.tmp')
        with open(tmp, 'w') as f: json.dump(d, f)
        os.replace(tmp, os.path.join(WORK, 'state.json'))
    except Exception as e:
        print('dump failed', repr(e), file=sys.stderr)
    return True

def activate(a):
    st['win'] = open_markup(a, path, on_done)
    print('opened', st['win'], flush=True)
    GLib.timeout_add(100, dump)

app.connect('activate', activate)
app.run([])
EOF
rm -f $WORK/state.json $WORK/done.txt
( cd $WORK && WAYLAND_DISPLAY=wl-macshot GDK_BACKEND=wayland PYTHONPATH=$APP_DIR \
    python3 $WORK/launch.py "$1" > $WORK/app.out 2> $WORK/app.err ) &
APP_PID=$!
for i in $(seq 1 40); do [ -f $WORK/state.json ] && break; nap 0.25; done
nap 0.5
# the headless shell starts in the overview: leave it so input reaches the window
leave_overview
}
leave_overview() {
local ok=0
# isolated session only (run-test.sh): no hot corner, park the virtual pointer first
gsettings set org.gnome.desktop.interface enable-hot-corners false
E "__move(960,600)" > /dev/null; nap 0.5
for i in $(seq 1 30); do
  if E "Main.overview.hide(); Main.layoutManager._startingUp || Main.overview.visible || Main.overview.animationInProgress" | grep -q false; then
    ok=$((ok+1)); [ $ok -ge 3 ] && break
  else ok=0; fi
  nap 0.3
done
}

# frame of the markup window -> "x y w h"
frame() {
E "global.get_window_actors().map(a=>a.meta_window).filter(w=>(w.get_title()||'').startsWith('Markup')).map(w=>{const r=w.get_frame_rect(); return [r.x,r.y,r.width,r.height].join(' ')})[0] || ''" | sed "s/.*, '\(.*\)')/\1/; s/\"//g"
}

# S expr : evaluate a python expression over the state dict s (and frame fx,fy)
S() {
local F; F=$(frame)
python3 - "$F" "$1" <<'EOF'
import json, os, sys
fx, fy, fw, fh = map(float, (sys.argv[1] or '0 0 0 0').split())
s = json.load(open(os.environ['WORK'] + '/state.json'))
def img(ix, iy):   # image px -> stage "x,y"
    sc, ox, oy, sx, sy = s['t']; ax, ay = s['area'][:2]
    return '%d,%d' % (round(fx + ax + ox + (ix - sx) * sc), round(fy + ay + oy + (iy - sy) * sc))
def btn(name):
    x, y = s['btn'][name]; return '%d,%d' % (round(fx + x), round(fy + y))
print(eval(sys.argv[2]))
EOF
}

click() { E "__move($1)"; nap 0.15; E "__btn(true)"; nap 0.1; E "__btn(false)"; nap 0.4; }
# drag "x,y" "x,y" : press at first, move in steps, release at last
drag() {
python3 - "$1" "$2" > $WORK/drag.pts <<'EOF'
import sys
a = list(map(float, sys.argv[1].split(','))); b = list(map(float, sys.argv[2].split(',')))
for i in range(0, 9): t = i / 8; print('%d,%d' % (round(a[0] + (b[0] - a[0]) * t), round(a[1] + (b[1] - a[1]) * t)))
EOF
E "__move($1)"; nap 0.2; E "__btn(true)"; nap 0.15
while read p; do E "__move($p)" > /dev/null; nap 0.05; done < $WORK/drag.pts
nap 0.15; E "__btn(false)"; nap 0.4
}

# shot NAME : screenshot of the markup window's frame into $WORK/NAME.png
shot() {
local F; F=($(frame))
E "const st = Gio.File.new_for_path('$WORK/$1.png').replace(null, false, 0, null); new Shell.Screenshot().screenshot_area(${F[0]}, ${F[1]}, ${F[2]}, ${F[3]}, st, (o, r) => { try { o.screenshot_area_finish(r); } finally { st.close(null); } }); 'ok'" > /dev/null
nap 0.8
}

pngsize() { python3 -c "import struct,sys;d=open(sys.argv[1],'rb').read(24);print('%dx%d' % struct.unpack('>II',d[16:24]))" "$1"; }

app_errors() {
echo "-- app stderr:"; grep -v '^$' $WORK/app.err | head -40
}

# px PNG x y : "r,g,b,a" of one pixel (cairo ARGB32, premultiplied; fine for opaque images)
px() {
python3 - "$@" <<'PYEOF'
import cairo, sys
s = cairo.ImageSurface.create_from_png(sys.argv[1]); x, y = int(sys.argv[2]), int(sys.argv[3])
d = s.get_data(); o = y * s.get_stride() + x * 4
b, g, r, a = d[o], d[o + 1], d[o + 2], d[o + 3]
print('%d,%d,%d,%d' % (r, g, b, a))
PYEOF
}
J() { python3 -c "import json,os,sys; s=json.load(open(os.environ['WORK']+'/state.json')); print(eval(sys.argv[1]))" "$1"; }
check() { if [ "$2" = "$3" ]; then echo "PASS $1 ($2)"; else echo "FAIL $1: got '$2' want '$3'"; fi; }
wait_done() { for i in $(seq 1 30); do [ -f $WORK/done.txt ] && break; nap 0.2; done; cat $WORK/done.txt 2>/dev/null || echo "no done"; wait $APP_PID 2>/dev/null; }
close_win() { E "global.get_window_actors().map(a=>a.meta_window).filter(w=>(w.get_title()||'').startsWith('Markup')).map(w=>{w.delete(global.get_current_time()); return 1}).length" | sed "s/.*'\(.*\)')/\1/"; nap 0.8; }
nwin() { E "global.get_window_actors().map(a=>a.meta_window).filter(w=>(w.get_title()||'').startsWith('Markup')).length" | sed "s/.*'\(.*\)')/\1/"; }
