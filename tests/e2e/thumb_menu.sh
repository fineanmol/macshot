# Right-click menu: opens; Save to Documents (Documents redirected into the run dir), Delete.
source $HARNESS/lib.sh; source $HARNESS/thumb_lib.sh
RT=$XDG_RUNTIME_DIR/macshot; D=$WORK/Desktop; DOCS=$WORK/Documents
mkdir -p $DOCS $XDG_CONFIG_HOME
printf 'XDG_DESKTOP_DIR="%s"\nXDG_DOCUMENTS_DIR="%s"\n' "$D" "$DOCS" > $XDG_CONFIG_HOME/user-dirs.dirs
got=$(python3 -c "from gi.repository import GLib; print(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS))")
if [ "$got" != "$DOCS" ]; then echo "ABORT: Documents resolves to $got, not the run dir"; exit 1; fi
echo "Documents -> $got"
setup_input >/dev/null; setup_input_extra
GS set org.gnome.shell.extensions.macshot thumbnail-timeout 4
mkdir -p $RT

# rightclick TITLE: opens the menu at the card centre
rightclick() { read CX CY <<< "$(thumb_center $1)"; CX=${CX%.*}; CY=${CY%.*}; E "__move($CX,$CY)" >/dev/null; nap 0.3; E "__btn3(true)" >/dev/null; nap 0.05; E "__btn3(false)" >/dev/null; nap 0.8; }
# popup_item_rect: bounding box of the popup surface (the menu)
popup() { E "global.get_window_actors().map(a=>{const w=a.meta_window; const r=w.get_frame_rect(); return [w.get_title(), w.get_window_type(), r.x,r.y,r.width,r.height].join(',')}).join(' | ')"; }

# pick DY : click the menu item DY px below the popup's top edge
pick() { read PX PY <<< "$(E "(()=>{const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_window_type()===9); if(!w) return ''; const r=w.get_frame_rect(); return (r.x+80)+' '+(r.y+$1)})()" | sed -E "s/^\(true, '\"?//; s/\"?'\)$//")"
  [ -z "$PX" ] && { echo "no popup"; return; }
  E "__move($PX,$PY)" >/dev/null; nap 0.3; E "__btn(true)" >/dev/null; nap 0.05; E "__btn(false)" >/dev/null; nap 0.8; }
park() { E "__move(100,100)" >/dev/null; nap 0.2; }

echo "== menu opens and holds the timer"
show_thumb m1 800 600 1; wait_thumb macshot-thumbnail-1
rightclick macshot-thumbnail-1
popup
shot_area menu1 4900 600 460 600
nap 5
check "m1 kept while menu open" "$(exists $RT/m1.png)" "exists"
echo "== Save to Documents"
pick 55; park
check "m1 in Documents" "$(exists $DOCS/m1.png)" "exists"
check "m1 not on Desktop" "$(exists $D/m1.png)" "missing"
check "m1 temp gone" "$(exists $RT/m1.png)" "missing"

echo "== Delete"
show_thumb m2 400 300 1; wait_thumb macshot-thumbnail-2
rightclick macshot-thumbnail-2; pick 208; park
check "m2 temp gone" "$(exists $RT/m2.png)" "missing"
check "m2 not saved" "$(exists $D/m2.png)$(exists $DOCS/m2.png)" "missingmissing"

echo "== Save to Desktop"
show_thumb m3 400 300 1; wait_thumb macshot-thumbnail-3
rightclick macshot-thumbnail-3; pick 23; park
check "m3 on Desktop" "$(exists $D/m3.png)" "exists"

echo "== Close (saves)"
show_thumb m4 400 300 1; wait_thumb macshot-thumbnail-4
rightclick macshot-thumbnail-4; pick 240; park
check "m4 saved by Close" "$(exists $D/m4.png)" "exists"

echo "== Save to Clipboard"
show_thumb m5 400 300 1; wait_thumb macshot-thumbnail-5
rightclick macshot-thumbnail-5; pick 87; park
check "m5 temp gone" "$(exists $RT/m5.png)" "missing"
check "m5 no file" "$(exists $D/m5.png)" "missing"
nap 0.5
echo "clipboard mimetypes: $(E "St.Clipboard.get_default().get_mimetypes(St.ClipboardType.CLIPBOARD).join(',')")"
E "globalThis.__clip=-2; St.Clipboard.get_default().get_content(St.ClipboardType.CLIPBOARD,'image/png',(c,b)=>{globalThis.__clip = b ? b.get_size() : -1}); 'ok'" >/dev/null; nap 1
CL=$(E "__clip"); echo "clipboard image/png bytes: $CL"
check "m5 on clipboard" "$(echo $CL | grep -qE "'[1-9][0-9]*'" && echo yes || echo no)" "yes"

echo "== menu dismissed with Escape: timer resumes"
show_thumb m6 400 300 1; wait_thumb macshot-thumbnail-6
rightclick macshot-thumbnail-6; E "__key(['Escape'])" >/dev/null; nap 0.5; popup; park
nap 5
check "m6 saved after menu dismissed" "$(exists $D/m6.png)" "exists"
echo "windows: $(wins)"
ls -la $D $DOCS $RT
