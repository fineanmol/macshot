# Markup crop: corner + edge handle drags, move, Enter, Done -> exact output size and pixels.
source $HARNESS/lib.sh; source $HARNESS/markup_lib.sh
setup_input
mk_png $WORK/crop.png 800 500
launch $WORK/crop.png
check title "$(J "s['title']")" "Markup — crop.png"
click $(S "btn('crop')")
check crop-on "$(J "(s['cropping'], s['crop'])")" "(True, [0, 0, 800, 500])"
shot crop_start
drag $(S "img(800,500)") $(S "img(700,400)")
check corner-se "$(J "s['crop']")" "[0, 0, 700, 400]"
drag $(S "img(0,200)") $(S "img(100,200)")
check edge-w "$(J "s['crop']")" "[100, 0, 600, 400]"
drag $(S "img(400,200)") $(S "img(450,250)")
check move "$(J "s['crop']")" "[150, 50, 600, 400]"
shot crop_frame
E "__key(['Return'])" > /dev/null; nap 0.5
check enter-applies "$(J "(s['cropping'], s['out'], s['dirty'])")" "(False, [150, 50, 600, 400], True)"
shot crop_applied
click $(S "btn('done')")
wait_done
check out-size "$(pngsize $WORK/crop.png)" "600x400"
# grid line x=200 -> out x=50, y=100 -> out y=50; white elsewhere; source blue border is cropped away
check px-grid-x "$(px $WORK/crop.png 50 10)" "204,204,204,255"
check px-grid-y "$(px $WORK/crop.png 10 50)" "204,204,204,255"
check px-white "$(px $WORK/crop.png 20 20)" "255,255,255,255"
check px-corner "$(px $WORK/crop.png 0 0)" "255,255,255,255"
check px-br "$(px $WORK/crop.png 599 399)" "255,255,255,255"
app_errors
