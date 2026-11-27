# Markup: open the editor, check title + fit, screenshot.
source $HARNESS/lib.sh; source $HARNESS/markup_lib.sh
setup_input; E "Main.overview.hide(); Main.overview.visible"; nap 1
mk_png $WORK/shot.png 800 500
launch $WORK/shot.png
echo "frame: $(frame)"
cat $WORK/state.json; echo
E "global.get_window_actors().map(a=>a.meta_window.get_title()+'|'+a.meta_window.has_focus()).join(' ; ')"
shot open
app_errors
