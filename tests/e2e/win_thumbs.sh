# Thumbnail placement (thumbnailPlacer.js): 3 quick captures, then 3 stacked ShowThumbnail calls.
source $HARNESS/lib.sh
setup_input
E "Main.overview.hide(); 'hidden'"; nap 1
ov() { E "'overview=' + Main.overview.visible + ' modal=' + Main.modalCount"; }
ov
S() { GSETTINGS_SCHEMA_DIR=$MACSHOT_ROOT/extension/schemas gsettings set org.gnome.shell.extensions.macshot "$@"; }
S show-thumbnail true
S sound false
S thumbnail-timeout 6
E "[0,1].map(i=>{const g=global.display.get_monitor_geometry(i);const wa=Main.layoutManager.getWorkAreaForMonitor(i);return [i,g.x,g.y,g.width,g.height,'wa',wa.x,wa.y,wa.width,wa.height].join(',')}).join(' | ')"
thumbs() { E "global.get_window_actors().map(a=>a.meta_window).filter(w=>w.get_wm_class()==='io.github.fineanmol.Macshot').map(w=>{const r=w.get_frame_rect(); return [w.get_title(), r.x,r.y,r.width,r.height,'mon'+w.get_monitor(),'above='+w.is_above(),'skip='+w.is_skip_taskbar(),'type='+w.get_window_type()].join(',')}).join(' | ')"; }
drag() { E "__move($1,$2)"; nap 0.2; E "__key(['Control_L','Shift_L','4'])"; nap 0.8
  E "__btn(true)"; for p in "$(($1+100)),$(($2+100))" "$3,$4"; do E "__move($p)"; nap 0.1; done; E "__btn(false)"; }
echo "== 3 quick captures on monitor 1 (right)"
ov; drag 3600 100 3900 400; nap 2.5; thumbs; ov
drag 3600 500 3800 700; nap 1.5; thumbs
drag 4000 100 4400 300; nap 1.5; thumbs
E "Main.modalCount"
shot() { E "const s=Gio.File.new_for_path('$WORK/$1').replace(null,false,0,null); new Shell.Screenshot().screenshot(false,s).then(()=>s.close(null)); 'shot'"; nap 1; }
shot thumb1.png
files
echo "== 3 ShowThumbnail calls without CommitPending (stacking)"
f=$(ls "$WORK"/Desktop/*.png | head -1)
mkdir -p $XDG_RUNTIME_DIR/macshot
for i in 1 2 3; do cp "$f" $XDG_RUNTIME_DIR/macshot/stack$i.png
  gdbus call --session -d io.github.fineanmol.Macshot -o /io/github/fineanmol/Macshot -m io.github.fineanmol.Macshot.ShowThumbnail "$XDG_RUNTIME_DIR/macshot/stack$i.png" "$WORK/Desktop/stack$i.png" 1
  nap 0.7; done
nap 1.5; thumbs; ov
shot thumbs3.png
echo "== also capture on monitor 0 while stack on 1 (commits stack)"
echo "(waiting for timeouts)"; nap 9; thumbs; files
echo "== Alt+Tab list contains no thumbnails?"
drag 3600 100 3900 400; nap 2
E "global.display.get_tab_list(Meta.TabList.NORMAL, null).map(w=>w.get_title()).join(',')"
thumbs; nap 8; thumbs
