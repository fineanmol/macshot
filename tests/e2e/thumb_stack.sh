# Several thumbnails stack upward; a new capture over them commits them all and doesn't include them.
source $HARNESS/lib.sh; source $HARNESS/thumb_lib.sh
setup_input >/dev/null; setup_input_extra
GS set org.gnome.shell.extensions.macshot thumbnail-timeout 20
RT=$XDG_RUNTIME_DIR/macshot; D=$WORK/Desktop
show_thumb s1 800 600 1; show_thumb s2 400 300 1; show_thumb s3 300 600 1
wait_thumb macshot-thumbnail-3; nap 0.5
echo "windows: $(wins)"
shot_area stack 4900 300 460 900
Y=$(E "global.get_window_actors().map(a=>a.meta_window).filter(w=>w.get_title().startsWith('macshot-thumbnail')).sort((a,b)=>a.get_title().localeCompare(b.get_title())).map(w=>{const r=w.get_frame_rect(); return r.y+r.height}).join(',')")
echo "bottoms: $Y"
check "stacked upward (bottoms strictly decreasing)" "$(echo $Y | sed -E "s/^\(true, '\"//; s/\"'\)$//" | python3 -c "import sys; v=[int(x) for x in sys.stdin.read().split(',')]; print('yes' if all(a>b for a,b in zip(v,v[1:])) else 'no')")" "yes"
echo "== capture over the thumbnails (monitor 1 bottom-right)"
E "__move(4900,500)" >/dev/null; nap 0.3; E "__key(['Control_L','Shift_L','4'])" >/dev/null; nap 1
E "__btn(true)" >/dev/null; for p in "5000,700" "5200,1000" "5359,1199"; do E "__move($p)" >/dev/null; nap 0.1; done; E "__btn(false)" >/dev/null; nap 2
check "s1-s3 committed" "$(exists $D/s1.png)$(exists $D/s2.png)$(exists $D/s3.png)" "existsexistsexists"
APPCALL CommitPending >/dev/null; nap 0.5
ls $D
SHOTF=$(ls $D/Screenshot*.png | head -1)
check "capture has no thumbnail (red) pixels" "$(python3 -c "
import sys,gi; gi.require_version('GdkPixbuf','2.0'); from gi.repository import GdkPixbuf
p=GdkPixbuf.Pixbuf.new_from_file(sys.argv[1]); n=p.get_n_channels(); r=p.get_rowstride(); px=p.get_pixels()
red=sum(1 for y in range(0,p.get_height(),4) for x in range(0,p.get_width(),4) if px[y*r+x*n]>180 and px[y*r+x*n+1]<90 and px[y*r+x*n+2]<90)
print(p.get_width(), p.get_height(), 'red', red, file=sys.stderr); print('yes' if red==0 else 'no')" "$SHOTF")" "yes"
