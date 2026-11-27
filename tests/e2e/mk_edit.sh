# Markup v2: shape style popover (dash, arrowheads, shadow), fill, Alt-drag duplicate, arrow-key
# nudge (Shift = 10 px), Delete; text style (bold/italic/underline, alignment), text box resize.
source $HARNESS/lib.sh; source $HARNESS/mk_lib.sh
setup_input
mk_png $WORK/e.png 900 560
mlaunch $WORK/e.png
click $(S "btn('arrow')"); drag $(S "img(100,100)") $(S "img(400,100)")
click $(S "btn('style')"); nap 0.3
click $(S "btn('dash_True')")
click $(S "btn('heads_both')")
click $(S "btn('shadow')")
wshot style_popover
E "__key(['Escape'])" > /dev/null; nap 0.3
check arrow-style "$(J "(s['sd'][0]['dash'], s['sd'][0]['arrow_start'], s['sd'][0]['arrow'], s['sd'][0]['shadow'])")" "(True, True, True, True)"
E "__key(['Control_L','z'])" > /dev/null; nap 0.3
check undo-shadow "$(J "(s['sd'][0]['shadow'], s['sd'][0]['arrow_start'])")" "(False, True)"
E "__key(['Control_Shift_L','z'])" > /dev/null; nap 0.1
E "__key(['Control_L','Shift_L','z'])" > /dev/null; nap 0.3
check redo-shadow "$(J "s['sd'][0]['shadow']")" "True"

# rectangle with green fill, then Alt-drag a copy of it
click $(S "btn('fill')"); nap 0.3; click $(S "btn('fill_3')"); nap 0.2
click $(S "btn('rect')"); drag $(S "img(100,250)") $(S "img(250,400)")
check rect-fill "$(J "s['sd'][-1]['fill'] is not None and s['sd'][-1]['dash']")" "True"
E "__keydown('Alt_L')" > /dev/null
drag $(S "img(175,325)") $(S "img(475,325)")
E "__keyup('Alt_L')" > /dev/null; nap 0.3
check alt-dup "$(J "(s['shapes'][1:], [round(v) for v in s['sd'][1]['bounds']], [round(v) for v in s['sd'][2]['bounds']], s['selected'])")" "(['RectShape', 'RectShape'], [100, 250, 250, 400], [400, 250, 550, 400], 2)"
# arrow keys nudge the selected copy
E "__key(['Right'])" > /dev/null; nap 0.15; E "__key(['Right'])" > /dev/null; nap 0.15
E "__key(['Shift_L','Down'])" > /dev/null; nap 0.3
check nudge "$(J "[round(v) for v in s['sd'][2]['bounds']]")" "[402, 260, 552, 410]"
E "__key(['Control_L','z'])" > /dev/null; nap 0.3
check nudge-one-undo "$(J "[round(v) for v in s['sd'][2]['bounds']] if len(s['sd']) > 2 else None")" "[400, 250, 550, 400]"
click $(S "img(475,252)")
E "__key(['Delete'])" > /dev/null; nap 0.3
check delete "$(J "s['shapes']")" "['LineShape', 'RectShape']"
wshot edit_shapes

# text: italic + underline + centre, then widen the box with its handle
click $(S "btn('text')")
click $(S "img(600,150)")
for k in H e l l o space w o r l d; do E "__key(['$k'])" > /dev/null; nap 0.04; done
E "__key(['Return'])" > /dev/null; nap 0.4
click $(S "img(640,165)")        # select the text box
click $(S "btn('textstyle')"); nap 0.3
click $(S "btn('text_italic')"); click $(S "btn('text_underline')"); click $(S "btn('align_center')")
click $(S "btn('textcolor_4')")
wshot textstyle_popover
E "__key(['Escape'])" > /dev/null; nap 0.3
check text-style "$(J "[(d['italic'], d['underline'], d['bold'], d['align'], d['stroke'][2] > 0.9) for d in s['sd'] if d['type'] == 'TextShape']")" "[(True, True, True, 'center', True)]"
H=$(J "'%d,%d' % tuple([d for d in s['sd'] if d['type'] == 'TextShape'][0]['handles']['e'])")
HX=${H%,*}; HY=${H#*,}
drag $(S "img($H)") $(S "img($((HX + 120)),$HY)")
check text-box-w "$(J "[round(d['box_w']) > 150 for d in s['sd'] if d['type'] == 'TextShape']")" "[True]"
wshot text_box
click $(S "btn('done')"); wait_done
python3 - $WORK/e.png <<'PY'
import cairo, sys
s = cairo.ImageSurface.create_from_png(sys.argv[1]); d = s.get_data(); st = s.get_stride()
def p(x, y): o = y * st + x * 4; return (d[o + 2], d[o + 1], d[o])
red = lambda c: c[0] > 200 and c[1] < 90 and c[2] < 90
def ok(name, cond, extra=''): print('PASS %s' % name if cond else 'FAIL %s %s' % (name, extra))
row = [red(p(x, 100)) for x in range(130, 370)]
ok('dashed-shaft', any(row) and not all(row), sum(row))
ok('start-head', red(p(104, 100)))
ok('end-head', red(p(396, 100)))
sh = p(250, 104)
ok('shadow-under-arrow', sh[0] < 245 and abs(sh[0] - sh[2]) < 12, sh)
g = p(175, 325)
ok('rect-green-fill', g[1] > 150 and g[0] < 100, g)
blue = lambda c: c[2] > 200 and c[0] < 80
n = sum(blue(p(x, y)) for x in range(560, 900) for y in range(140, 200))
ok('blue-text', n > 50, n)
PY
app_errors
