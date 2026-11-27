# Drag the thumbnail out into a GTK drop target: the receiver gets a nicely named file, nothing is
# saved to the Desktop. A drag dropped nowhere leaves the thumbnail up.
source $HARNESS/lib.sh; source $HARNESS/thumb_lib.sh
setup_input >/dev/null; setup_input_extra
GS set org.gnome.shell.extensions.macshot thumbnail-timeout 6
RT=$XDG_RUNTIME_DIR/macshot; D=$WORK/Desktop
WAYLAND_DISPLAY=wl-macshot python3 -c "
import gi, sys; gi.require_version('Gtk','4.0'); gi.require_version('Gdk','4.0'); from gi.repository import Gtk, Gdk
out=sys.argv[1]
app=Gtk.Application(application_id='org.example.DropTarget')
def act(a):
    w=Gtk.Window(application=a, title='drop-target'); w.set_default_size(800,600)
    box=Gtk.Box(); box.set_hexpand(True); box.set_vexpand(True); w.set_child(box)
    t=Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
    def drop(t, value, x, y):
        files=value.get_files(); open(out,'w').write('\n'.join(f.get_path()+' '+str(__import__('os').path.getsize(f.get_path())) for f in files)); return True
    t.connect('drop', drop); box.add_controller(t); w.present()
app.connect('activate', act); app.run([])" $WORK/dropped.txt > $WORK/drop.log 2>&1 &
TPID=$!
nap 2
echo "windows: $(wins)"
read TX TY <<< "$(E "(()=>{const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title()==='drop-target'); const r=w.get_frame_rect(); return (r.x+r.width/2)+' '+(r.y+r.height/2)})()" | sed -E "s/^\(true, '\"?//; s/\"?'\)$//")"
echo "target centre $TX $TY"
drag_to() { # x0 y0 x1 y1 : press, move up-left in steps, release
  E "__move($1,$2)" >/dev/null; nap 0.3; E "__btn(true)" >/dev/null; nap 0.1
  for f in 1 2 3 5 8 12 20; do E "__move($(( $1 - f*2 )),$(( $2 - f*3 )))" >/dev/null; nap 0.05; done
  for f in 0.2 0.4 0.6 0.8 1.0; do E "__move($(python3 -c "print(int($1+($3-$1)*$f))"),$(python3 -c "print(int($2+($4-$2)*$f))"))" >/dev/null; nap 0.1; done
  nap 0.3; E "__btn(false)" >/dev/null; nap 1; }

echo "== drag out into the drop target"
show_thumb d1 800 600 1; wait_thumb macshot-thumbnail-1
read CX CY <<< "$(thumb_center macshot-thumbnail-1)"
drag_to ${CX%.*} ${CY%.*} ${TX%.*} ${TY%.*}
echo "dropped: $(cat $WORK/dropped.txt 2>/dev/null)"
check "receiver got d1.png" "$(grep -q '/d1.png [1-9]' $WORK/dropped.txt 2>/dev/null && echo yes || echo no)" "yes"
nap 0.5
check "d1 not saved to Desktop" "$(exists $D/d1.png)" "missing"
check "d1 temp gone" "$(exists $RT/d1.png)" "missing"
check "thumbnail gone" "$(E "global.get_window_actors().filter(a=>a.meta_window.get_title().startsWith('macshot-thumbnail')).length")" "(true, '0')"

echo "== drag dropped nowhere (top bar area of monitor 1 has no target)"
show_thumb d2 800 600 1; wait_thumb macshot-thumbnail-2
read CX CY <<< "$(thumb_center macshot-thumbnail-2)"
drag_to ${CX%.*} ${CY%.*} 4200 400
nap 1
check "d2 thumbnail still up" "$(E "global.get_window_actors().filter(a=>a.meta_window.get_title()==='macshot-thumbnail-2').length")" "(true, '1')"
E "__move(100,100)" >/dev/null; nap 7
check "d2 saved after the timeout" "$(exists $D/d2.png)" "exists"
kill $TPID
