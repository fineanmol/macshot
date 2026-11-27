# Markup v2 e2e helpers (sourced by mk_*.sh after lib.sh). Reuses markup_lib.sh (mk_png, S, J,
# click, drag, shot, px, check, wait_done, ...) and replaces launch with a launcher that also
# dumps shape details and the centre of every widget in win.ui (popover items when open).
source $HARNESS/markup_lib.sh

# mlaunch PNG [TITLE]
mlaunch() {
cat > $WORK/mlaunch.py <<'EOF'
import dataclasses, json, os, sys
import gi
gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1')
from gi.repository import Adw, GLib, Gtk, Graphene
from macshot.markup import open_markup
WORK = os.environ['WORK']; path = sys.argv[1]; title = sys.argv[2] if len(sys.argv) > 2 else None
app = Adw.Application(application_id='io.github.fineanmol.MacshotMarkupV2Test')
st = {'win': None}

def on_done(saved):
    with open(os.path.join(WORK, 'done.txt'), 'a') as f:
        f.write('saved=%s\n' % saved)
    GLib.timeout_add(500, lambda: (app.quit(), False)[1])

def center(win, w):
    if w is None or not w.get_mapped(): return None
    native = w.get_native()
    if native is not None and native is not win:
        # inside a popover: its own surface, placed relative to the window's surface
        ok, b = w.compute_bounds(native)
        if not ok: return None
        surf = native.get_surface()
        ntx, nty = native.get_surface_transform()
        wtx, wty = win.get_surface_transform()
        x = surf.get_position_x() + ntx - wtx + b.origin.x
        y = surf.get_position_y() + nty - wty + b.origin.y
        return [x + b.size.width / 2, y + b.size.height / 2]
    ok, b = w.compute_bounds(win)
    if not ok: return None
    return [b.origin.x + b.size.width / 2, b.origin.y + b.size.height / 2]

def shape_dict(s):
    d = {k: v for k, v in dataclasses.asdict(s).items() if not isinstance(v, list)}
    d['type'] = type(s).__name__
    if hasattr(s, 'points') and isinstance(getattr(s, 'points'), list):
        d['npoints'] = len(s.points)
    d['bounds'] = list(s.bounds())
    d['handles'] = {n: list(p) for n, p in s.handles()}
    return d

def dump():
    win = st['win']
    if win is None: return True
    try:
        ok, p = win.area.compute_point(win, Graphene.Point().init(0, 0))
        t = win._current_transform()
        ed = win.editor
        btn = {k: center(win, w) for k, w in win.ui.items()}
        btn.update({k: center(win, b) for k, b in win.tool_btns.items()})
        btn['crop'] = center(win, win.crop_btn); btn['undo'] = center(win, win.undo_btn)
        btn['revert'] = center(win, win.revert_btn)
        d = {'title': win.get_title(), 'area': [p.x, p.y, win.area.get_width(), win.area.get_height()],
             't': [t.scale, t.ox, t.oy, t.src_x, t.src_y], 'tool': ed.tool, 'dirty': ed.dirty,
             'out': list(ed.doc.output_rect.as_tuple()), 'selected': ed.selected,
             'shapes': [type(s).__name__ for s in ed.doc.shapes],
             'sd': [shape_dict(s) for s in ed.doc.shapes],
             'sketch': ed.sketch_choice['kind'] if ed.sketch_choice else None,
             'sketch_pop': win.sketch_pop.get_visible(),
             'pops': [i for i, pp in enumerate(win._menu_pops) if pp.get_visible()],
             'can_undo': ed.history.can_undo, 'btn': btn,
             'win_size': [win.get_width(), win.get_height()]}
        tmp = os.path.join(WORK, 'state.json.tmp')
        with open(tmp, 'w') as f: json.dump(d, f)
        os.replace(tmp, os.path.join(WORK, 'state.json'))
    except Exception as e:
        print('dump failed', repr(e), file=sys.stderr)
    return True

def activate(a):
    st['win'] = open_markup(a, path, on_done, title=title) if title else open_markup(a, path, on_done)
    print('opened', st['win'], flush=True)
    GLib.timeout_add(100, dump)

app.connect('activate', activate)
app.run([])
EOF
rm -f $WORK/state.json $WORK/done.txt
( cd $WORK && WAYLAND_DISPLAY=wl-macshot GDK_BACKEND=wayland PYTHONPATH=$APP_DIR \
    python3 $WORK/mlaunch.py "$@" > $WORK/app.out 2> $WORK/app.err ) &
APP_PID=$!
for i in $(seq 1 40); do [ -f $WORK/state.json ] && break; nap 0.25; done
nap 0.5
leave_overview
}

# pick TOOL : choose a shape from the More Shapes popover
pick() { click $(S "btn('more')"); nap 0.3; click $(S "btn('shape_$1')"); nap 0.2; }

# path_drag "x,y" "x,y" ... : press at the first point, move through the rest (5 sub-steps each), release
path_drag() {
python3 - "$@" > $WORK/path.pts <<'EOF'
import sys
pts = [list(map(float, a.split(','))) for a in sys.argv[1:]]
print('%d,%d' % tuple(map(round, pts[0])))
for a, b in zip(pts, pts[1:]):
    for i in range(1, 6):
        t = i / 5; print('%d,%d' % (round(a[0] + (b[0] - a[0]) * t), round(a[1] + (b[1] - a[1]) * t)))
EOF
E "__move($1)" > /dev/null; nap 0.2; E "__btn(true)" > /dev/null; nap 0.15
while read p; do E "__move($p)" > /dev/null; nap 0.03; done < $WORK/path.pts
nap 0.15; E "__btn(false)" > /dev/null; nap 0.5
}

# wshot NAME : the markup window's frame plus a margin (popovers are separate surfaces)
wshot() {
local F; F=($(frame))
local x=$(( ${F[0]} > 40 ? ${F[0]} - 40 : 0 )) y=$(( ${F[1]} > 40 ? ${F[1]} - 40 : 0 ))
E "const st = Gio.File.new_for_path('$WORK/$1.png').replace(null, false, 0, null); new Shell.Screenshot().screenshot_area($x, $y, ${F[2]} + 80, ${F[3]} + 80, st, (o, r) => { try { o.screenshot_area_finish(r); } finally { st.close(null); } }); 'ok'" > /dev/null
nap 0.8
}
