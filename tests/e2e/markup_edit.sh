# Markup: Esc cancels crop, Undo (button + Ctrl+Z), arrow + rectangle land in Done output,
# Revert, close-with-edits dialog (Cancel / Discard / Keep Edits), close without edits.
source $HARNESS/lib.sh; source $HARNESS/markup_lib.sh
setup_input
RED="238,40,40,255"; WHITE="255,255,255,255"
echo "=== e.png: crop cancel / undo / shapes / Done"
mk_png $WORK/e.png 800 500
launch $WORK/e.png
click $(S "btn('crop')")
drag $(S "img(800,500)") $(S "img(600,400)")
check crop-dragged "$(J "s['crop']")" "[0, 0, 600, 400]"
E "__key(['Escape'])" > /dev/null; nap 0.5
check esc-cancels "$(J "(s['cropping'], s['out'], s['dirty'])")" "(False, [0, 0, 800, 500], False)"
click $(S "btn('crop')")
check crop-reopens-full "$(J "s['crop']")" "[0, 0, 800, 500]"
drag $(S "img(800,500)") $(S "img(600,400)")
E "__key(['Return'])" > /dev/null; nap 0.5
check applied "$(J "s['out']")" "[0, 0, 600, 400]"
click $(S "btn('undo')")
check undo-button "$(J "(s['out'], s['dirty'])")" "([0, 0, 800, 500], False)"
click $(S "btn('crop')"); drag $(S "img(0,0)") $(S "img(100,50)"); E "__key(['Return'])" > /dev/null; nap 0.5
check applied2 "$(J "s['out']")" "[100, 50, 700, 450]"
E "__key(['Control_L','z'])" > /dev/null; nap 0.5
check undo-ctrl-z "$(J "(s['out'], s['dirty'])")" "([0, 0, 800, 500], False)"
click $(S "btn('arrow')")
check tool-arrow "$(J "s['tool']")" "arrow"
drag $(S "img(100,100)") $(S "img(300,250)")
click $(S "btn('rect')")
drag $(S "img(400,100)") $(S "img(600,300)")
check shapes "$(J "s['shapes']")" "['LineShape', 'RectShape']"
shot shapes
click $(S "btn('done')")
wait_done
check size "$(pngsize $WORK/e.png)" "800x500"
check arrow-mid "$(px $WORK/e.png 200 175)" "$RED"
check arrow-tip "$(px $WORK/e.png 290 242)" "$RED"
check arrow-off "$(px $WORK/e.png 220 120)" "$WHITE"
check rect-left "$(px $WORK/e.png 400 200)" "$RED"
check rect-top "$(px $WORK/e.png 500 100)" "$RED"
check rect-bottom "$(px $WORK/e.png 500 300)" "$RED"
check rect-inside "$(px $WORK/e.png 450 150)" "$WHITE"
check rect-outside "$(px $WORK/e.png 450 320)" "$WHITE"

echo "=== f.png: Revert, close dialog Cancel then Discard"
mk_png $WORK/f.png 800 500; M0=$(md5sum < $WORK/f.png)
launch $WORK/f.png
click $(S "btn('arrow')"); drag $(S "img(100,100)") $(S "img(300,250)")
check drawn "$(J "(s['shapes'], s['dirty'])")" "(['LineShape'], True)"
click $(S "btn('revert')")
check revert "$(J "(s['shapes'], s['dirty'])")" "([], False)"
click $(S "btn('undo')")
check undo-revert "$(J "(s['shapes'], s['dirty'])")" "(['LineShape'], True)"
close_win > /dev/null
check dialog-shown "$(J "s['dialog']")" "True"
shot dialog
click $(S "btn('dlg_Cancel')")
check cancel-keeps-window "$(nwin),$(J "s['dialog']")" "1,False"
close_win > /dev/null
click $(S "btn('dlg_Discard')")
wait_done
check discard-unchanged "$(md5sum < $WORK/f.png)" "$M0"

echo "=== g.png: close dialog Keep Edits"
mk_png $WORK/g.png 800 500
launch $WORK/g.png
click $(S "btn('rect')"); drag $(S "img(400,100)") $(S "img(600,300)")
close_win > /dev/null
click $(S "btn('dlg_Keep Edits')")
wait_done
check keep-saved "$(px $WORK/g.png 400 200)" "$RED"

echo "=== h.png: close without edits"
mk_png $WORK/h.png 800 500
launch $WORK/h.png
close_win > /dev/null
wait_done
check closed "$(nwin)" "0"
app_errors
