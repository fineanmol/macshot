# ⌘⇧5 toolbar: open, look, selection editing, capture, memory, drag, Esc/✕, leaks.
source $HARNESS/lib.sh
source $HARNESS/core_lib.sh
source $HARNESS/tb_lib.sh
setup_input >/dev/null
no_hot_corners
wait_ready
GS show-thumbnail false; GS sound false; nap 0.3
pattern_on >/dev/null; nap 0.4
UI0=$(uichildren)
tb_load

echo "== T1 open on monitor under pointer (pointer on monitor 0)"
E "__move(1000,600)" >/dev/null; nap 0.2
tb_open; tb_state
echo "bar rect: $(actor_rect macshotToolbar)"
stage_shot tb_open.png

echo "== T2 tooltip and options menu look"
c=$(actor_center macshotMode-capture-window); E "__move(${c%,*},${c#*,})" >/dev/null; nap 0.9
stage_shot tb_tooltip.png
click_actor macshotOptions; nap 0.3
echo "menu rect: $(actor_rect macshotToolbarMenu)"
stage_shot tb_menu.png
E "__key(['Escape'])" >/dev/null; nap 0.3
echo "after Esc (menu only): $(tb_state) menu=$(actor_rect macshotToolbarMenu)"

echo "== T3 selection editing"
Ev "JSON.stringify(__tb.selection)"
# default on monitor 0 (3440x1440 here): centred half size
S=$(Ev "const r=__tb.selection.rect; [r.x,r.y,r.width,r.height].join(' ')"); set -- $S; X=$1; Y=$2; W=$3; H=$4
echo "sel: $X $Y $W $H"
drag $((X+W)) $((Y+H)) $((X+W-200)) $((Y+H-100))        # se handle
echo "after se-resize: $(Ev "JSON.stringify(__tb.selection.rect)")"
drag $((X+50)) $((Y+50)) $((X-150)) $((Y-50))           # move inside
echo "after move: $(Ev "JSON.stringify(__tb.selection.rect)")"
S=$(Ev "const r=__tb.selection.rect; [r.x,r.y,r.width,r.height].join(' ')"); set -- $S
drag $1 $(( $2 + $4/2 )) $(( $1 - 30 )) $(( $2 + $4/2 + 40 ))  # w edge handle (dy ignored)
echo "after w-resize: $(Ev "JSON.stringify(__tb.selection.rect)")"
stage_shot tb_edited.png
click_at 100 100
echo "after click outside (no change): $(Ev "JSON.stringify(__tb.selection.rect)")"
drag 200 150 700 450
echo "after new drag outside: $(Ev "JSON.stringify(__tb.selection)")"

echo "== T4 Enter captures the selection; toolbar closes; last-selection saved"
n0=$(nfiles); E "__key(['Return'])" >/dev/null; nap 2
echo "files+$(( $(nfiles)-n0 )) $(tb_state) last-selection=$(GG last-selection)"
keep T4
cmp_region T4 200 150 500 300

echo "== T5 reopen restores the last selection (remember-selection on)"
E "__move(1000,600)" >/dev/null; tb_open >/dev/null; Ev "JSON.stringify(__tb.selection)"
echo "== T6 drag the bar by its background; position remembered"
B=$(actor_rect macshotToolbar); IFS=, read bx by bw bh <<< "$B"; echo "bar before: $B"
drag $((bx+3)) $((by+bh/2)) $((bx+3-400)) $((by+bh/2-500))
echo "bar after: $(actor_rect macshotToolbar) toolbar-position=$(GG toolbar-position) $(tb_state)"
click_actor macshotOptions >/dev/null; nap 0.2; echo "menu rect near moved bar: $(actor_rect macshotToolbarMenu)"
E "__key(['Escape'])" >/dev/null; nap 0.2
click_actor macshotMode-capture-screen; nap 0.2  # close via ✕ next
stage_shot tb_screenmode.png
E "__key(['Escape'])" >/dev/null; nap 0.4
echo "Esc closes: $(tb_state)"
E "__move(1000,600)" >/dev/null; tb_open >/dev/null
echo "reopen at remembered spot: $(actor_rect macshotToolbar) mode=$(Ev '__tb.mode')"
E "__move(4000,600)" >/dev/null; nap 0.1; Ev "__tb.close(); 'x'" >/dev/null; tb_open >/dev/null
echo "open on monitor 1 (bottom centre there): $(actor_rect macshotToolbar)"

echo "== T7 entire screen: click a display captures it"
n0=$(nfiles); click_at 4000 300; nap 2
echo "files+$(( $(nfiles)-n0 )) $(tb_state)"; newest 1
echo "== T8 entire screen: Enter captures every display"
E "__move(1000,600)" >/dev/null; tb_open >/dev/null
n0=$(nfiles); E "__key(['KP_Enter'])" >/dev/null; nap 2.5
echo "files+$(( $(nfiles)-n0 ))"; newest 2

echo "== T9 ✕ closes"
GS toolbar-mode capture-selection; tb_open >/dev/null
click_actor macshotToolbar >/dev/null
Ev "(()=>{const b=__tb._bar.get_first_child(); const [x,y]=b.get_transformed_position(); return Math.round(x+b.width/2)+','+Math.round(y+b.height/2);})()" > $WORK/tb_x_$$; c=$(cat $WORK/tb_x_$$); rm -f $WORK/tb_x_$$
click_at ${c%,*} ${c#*,}
echo "✕: $(tb_state)"

echo "== T10 leaks"
for i in 1 2 3; do tb_open >/dev/null; click_actor macshotOptions >/dev/null; E "__key(['Escape'])" >/dev/null; E "__key(['Escape'])" >/dev/null; nap 0.3; done
echo "uiGroup children $(uichildren) (before $UI0) $(grab_state)"
grep -i "macshot\|toolbar\|JS ERROR" $WORK/shell.log | grep -iv "thumbnail placer" | head -20
