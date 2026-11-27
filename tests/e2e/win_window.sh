# Window mode (PLAN §1.3) end to end: shadow/tight/covered captures, Space back, Esc cancel.
source $HARNESS/lib.sh
setup_input
E "Main.overview.hide(); 'hidden'"; nap 1
S() { GSETTINGS_SCHEMA_DIR=$MACSHOT_ROOT/extension/schemas gsettings set org.gnome.shell.extensions.macshot "$@"; }
S show-thumbnail false
S sound false
# tiny GTK4 window of known size and solid colour: win.py TITLE W H COLOR
cat > $WORK/win.py <<'PY'
import sys, gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gdk
title, w, h, color = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
app = Gtk.Application(application_id='org.macshot.e2e.' + title)
def act(a):
    css = Gtk.CssProvider(); css.load_from_string('window.%s { background: %s; }' % (title, color))
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, 800)
    win = Gtk.ApplicationWindow(application=a, title=title, default_width=w, default_height=h)
    win.add_css_class(title); win.set_titlebar(Gtk.Box()); win.present()
app.connect('activate', act); app.run([])
PY
WAYLAND_DISPLAY=wl-macshot python3 $WORK/win.py winA 600 400 '#d03030' > $WORK/winA.log 2>&1 &
APID=$!
nap 3
echo "== monitors"
E "[0,1].map(i=>{const g=global.display.get_monitor_geometry(i);return [i,g.x,g.y,g.width,g.height].join(',')}).join(' | ')"
W() { E "const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title()==='$1'); $2"; }
W winA "w.move_frame(true,200,200); 'moved'"
nap 1
W winA "const f=w.get_frame_rect(), b=w.get_buffer_rect(); [f.x,f.y,f.width,f.height,'buf',b.x,b.y,b.width,b.height].join(',')"
shot() { E "const s=Gio.File.new_for_path('$WORK/$1').replace(null,false,0,null); new Shell.Screenshot().screenshot(false,s).then(()=>s.close(null)); 'shot'"; nap 1; }
pyc() { python3 - "$@" <<'PY'
import sys, gi
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import GdkPixbuf
p = GdkPixbuf.Pixbuf.new_from_file(sys.argv[1]); w, h = p.get_width(), p.get_height(); n = p.get_n_channels(); rs = p.get_rowstride(); d = p.get_pixels()
def px(x, y): o = y*rs + x*n; return tuple(d[o:o+n])
print('  size', w, h, 'alpha', p.get_has_alpha(), 'corners', px(0,0), px(w-1,0), px(0,h-1), px(w-1,h-1), 'center', px(w//2,h//2))
for a in sys.argv[2:]:
    x, y = map(int, a.split(',')); print('  px', a, px(x, y))
PY
}
newest() { ls -t "$WORK"/Desktop/*.png 2>/dev/null | head -1; }

echo "== window mode, highlight screenshot"
echo "baseline modalCount:"; E "Main.modalCount"
E "__move(50,50)"; nap 0.3; E "__key(['Control_L','Shift_L','4'])"; nap 0.8
E "__key(['space'])"; nap 0.5
E "__move(500,400)"; nap 0.3; E "__move(501,401)"; nap 0.5
E "Main.modalCount"
shot highlight.png
echo "== click: shadowed capture"
E "__btn(true)"; nap 0.1; E "__btn(false)"; nap 3
E "Main.modalCount"
files; f=$(newest); [ -n "$f" ] && pyc "$f" && mv "$f" $WORK/shadow.png

echo "== alt+click: tight capture"
E "__key(['Control_L','Shift_L','4'])"; nap 0.8; E "__key(['space'])"; nap 0.5
E "__move(500,400)"; nap 0.3
E "__keydown('Alt_L')"; nap 0.1; E "__btn(true)"; nap 0.1; E "__btn(false)"; nap 0.1; E "__keyup('Alt_L')"; nap 3
E "Main.modalCount"
files; f=$(newest); [ -n "$f" ] && pyc "$f" && mv "$f" $WORK/tight.png

echo "== covered window"
WAYLAND_DISPLAY=wl-macshot python3 $WORK/win.py winB 300 300 '#3050d0' > $WORK/winB.log 2>&1 &
BPID=$!
nap 3
W winB "w.move_frame(true,600,400); w.activate(global.get_current_time()); 'moved'"; nap 1
W winB "const f=w.get_frame_rect(); [f.x,f.y,f.width,f.height].join(',')"
E "__key(['Control_L','Shift_L','4'])"; nap 0.8; E "__key(['space'])"; nap 0.5
E "__move(300,300)"; nap 0.5
shot covered-highlight.png
E "__keydown('Alt_L')"; nap 0.1; E "__btn(true)"; nap 0.1; E "__btn(false)"; nap 0.1; E "__keyup('Alt_L')"; nap 3
# (600,400)-(200,200) = (400,200) inside A, under B
files; f=$(newest); [ -n "$f" ] && pyc "$f" 450,250 590,390 && mv "$f" $WORK/covered.png

echo "== space returns to crosshair, esc cancels"
E "__key(['Control_L','Shift_L','4'])"; nap 0.8; E "__key(['space'])"; nap 0.5
E "Main.modalCount + ' ' + Main.uiGroup.get_children().map(c=>c.name).filter(Boolean).join(',')"
E "__key(['space'])"; nap 0.5
E "Main.modalCount + ' ' + Main.uiGroup.get_children().map(c=>c.name).filter(Boolean).join(',')"
shot crosshair.png
E "__key(['Escape'])"; nap 0.5
E "Main.modalCount + ' ' + Main.uiGroup.get_children().map(c=>c.name).filter(Boolean).join(',')"
echo "== esc from window mode"
E "__key(['Control_L','Shift_L','4'])"; nap 0.8; E "__key(['space'])"; nap 0.5
E "__key(['Escape'])"; nap 0.5
E "Main.modalCount + ' ' + Main.uiGroup.get_children().map(c=>c.name).filter(Boolean).join(',')"
files
kill $APID $BPID
