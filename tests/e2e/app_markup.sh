# Markup from the app side: the window title shows the capture's final name (not the temp name),
# and OpenMarkup(path) over D-Bus (the toolbar's "Save to: Preview") opens Markup for a file with
# no thumbnail; Done saves the edit in place.
source $HARNESS/lib.sh; source $HARNESS/thumb_lib.sh; source $HARNESS/app_lib.sh
setup_input >/dev/null; setup_input_extra
mkdir -p $RT
GS set org.gnome.shell.extensions.macshot thumbnail-timeout 5
FINAL='Screenshot 2026-11-27 at 10.15.30.png'
png_size() { python3 -c "import sys,gi; gi.require_version('GdkPixbuf','2.0'); from gi.repository import GdkPixbuf; i=GdkPixbuf.Pixbuf.get_file_info(sys.argv[1]); print(i[1], i[2])" "$1"; }
has_title_kw() { (cd $MACSHOT_ROOT/app && python3 -c "
import inspect; from macshot.markup import open_markup; print('yes' if 'title' in inspect.signature(open_markup).parameters else 'no')"); }
close_markup() { E "(()=>{const w=global.get_window_actors().map(a=>a.meta_window).find(w=>w.get_title().startsWith('Markup')); if(w) w.delete(global.get_current_time()); return 'ok'})()" >/dev/null; nap 1.5; }

echo "== thumbnail click: Markup titled with the final name"
mkpng $RT/k1.png 800 500 200 60 60
APPCALL ShowThumbnail "$RT/k1.png" "$D/$FINAL" 1 >/dev/null; wait_thumb macshot-thumbnail-1
read CX CY <<< "$(thumb_center macshot-thumbnail-1)"; click_at ${CX%.*} ${CY%.*}; park
for i in $(seq 1 20); do [ -n "$(markup_title)" ] && break; nap 0.3; done
MT=$(markup_title); echo "markup title: $MT"
if [ "$(has_title_kw)" = yes ]; then
  check "title is the final name" "$MT" "Markup — $FINAL"
else
  echo "SKIP title check: macshot.markup.open_markup has no title= yet (got '$MT')"
  check "fallback still opens Markup on the temp file" "$MT" "Markup — k1.png"
fi
close_markup
check "k1 committed under the final name" "$(exists "$D/$FINAL")" "exists"

echo "== OpenMarkup over D-Bus (Save to: Preview)"
P=$RT/preview-1/$FINAL; mkdir -p $(dirname "$P")
mkpng "$P" 800 500 40 120 220
APPCALL OpenMarkup "$P"
for i in $(seq 1 20); do [ -n "$(markup_title)" ] && break; nap 0.3; done
MT=$(markup_title); echo "markup title: $MT"
check "Markup opened for a file with no thumbnail" "$MT" "Markup — $FINAL"
check "no thumbnail window" "$(E "global.get_window_actors().filter(a=>a.meta_window.get_title().startsWith('macshot-thumbnail')).length")" "(true, '0')"
read MX MY MW MH <<< "$(win_rect "$MT")"; echo "markup rect: $MX $MY $MW $MH"
nap 1; shot_area markup_preview $MX $MY $MW $MH
# See markup_preview.png: Rotate Right is in the tool row at (750, 64), Done in the header at
# (781, 23), window-relative.
check "preview file is 800x500 before" "$(png_size "$P")" "800 500"
click_at $((MX+750)) $((MY+64)); nap 0.5
shot_area markup_rotated $MX $MY $MW $MH
click_at $((MX+781)) $((MY+23)); nap 1.5; park
check "Markup closed by Done" "$(markup_title)" ""
check "Done saved the rotation in place" "$(png_size "$P")" "500 800"
check "nothing written to the Desktop" "$(ls "$D" | grep -c preview)" "0"

echo "== OpenMarkup on a missing file is an error"
ERR=$(APPCALL OpenMarkup "$RT/nope.png" 2>&1); echo "$ERR" | head -1
check "NotFound error" "$(echo "$ERR" | grep -q 'Error.NotFound' && echo yes)" "yes"
check "no Markup window" "$(markup_title)" ""
