# Markup v2: toolbar layout and every popover, screenshotted for a visual check; title kwarg.
source $HARNESS/lib.sh; source $HARNESS/mk_lib.sh
setup_input
mk_png $WORK/look.png 900 560
mlaunch $WORK/look.png "Screenshot 2026-11-27 at 10.00.00.png"
check title "$(J "s['title']")" "Markup — Screenshot 2026-11-27 at 10.00.00.png"
echo "frame $(frame) win $(J "s['win_size']")"
wshot look_toolbar
for m in more style border fill textstyle share; do
  click $(S "btn('$m')"); nap 0.4
  check "pop-$m-open" "$(J "len(s['pops'])")" "1"
  wshot look_pop_$m
  E "__key(['Escape'])" > /dev/null; nap 0.4
done
check no-pop "$(J "s['pops']")" "[]"
close_win > /dev/null; wait_done
app_errors
