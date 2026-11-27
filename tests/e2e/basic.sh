source $HARNESS/lib.sh
setup_input
echo "== thumbnail off: Ctrl+Shift+3"
GSETTINGS_SCHEMA_DIR=$MACSHOT_ROOT/extension/schemas gsettings set org.gnome.shell.extensions.macshot show-thumbnail false
nap 0.5; E "__key(['Control_L','Shift_L','3'])"; nap 3; files
echo "== Ctrl+Shift+4 drag 100,100 -> 500,400 on monitor 0"
E "__move(50,50)"; nap 0.3; E "__key(['Control_L','Shift_L','4'])"; nap 1
E "__move(100,100)"; nap 0.2; E "__btn(true)"; nap 0.2
for p in "200,200" "350,300" "500,400"; do E "__move($p)"; nap 0.1; done
E "__btn(false)"; nap 3; files
echo "== thumbnail on: Ctrl+Shift+4 drag on monitor 1 (x>3440)"
GSETTINGS_SCHEMA_DIR=$MACSHOT_ROOT/extension/schemas gsettings set org.gnome.shell.extensions.macshot show-thumbnail true
E "__move(3600,100)"; nap 0.3; E "__key(['Control_L','Shift_L','4'])"; nap 1
E "__btn(true)"; for p in "3700,200" "3900,400"; do E "__move($p)"; nap 0.1; done; E "__btn(false)"; nap 3
gdbus call --session -d org.freedesktop.DBus -o /org/freedesktop/DBus -m org.freedesktop.DBus.NameHasOwner io.github.fineanmol.Macshot
E "global.get_window_actors().map(a=>{const w=a.meta_window; const r=w.get_frame_rect(); return [w.get_wm_class(), w.get_title(), r.x,r.y,r.width,r.height, w.is_above(), w.is_skip_taskbar()].join(',')}).join(' | ')"
ls -la $WORK/rt/macshot 2>&1
echo "(waiting thumbnail timeout)"; nap 7; files
