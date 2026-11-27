# Markup v2: Sketch recognises a rough rectangle (popover offers the original), Draw keeps the
# freehand stroke, Highlight dims everything outside it.
source $HARNESS/lib.sh; source $HARNESS/mk_lib.sh
setup_input
mk_png $WORK/k.png 900 560
mlaunch $WORK/k.png
click $(S "btn('sketch')")
check tool-sketch "$(J "s['tool']")" "sketch"
# a rough, slightly wobbly, not-quite-closed rectangle
path_drag $(S "img(100,100)") $(S "img(250,96)") $(S "img(402,104)") $(S "img(398,200)") \
          $(S "img(404,300)") $(S "img(250,306)") $(S "img(96,298)") $(S "img(102,200)") $(S "img(100,112)")
nap 0.5
check sketch-rect "$(J "(s['shapes'], s['sketch'])")" "(['RectShape'], 'rect')"
check sketch-bounds "$(J "all(abs(a - b) <= 8 for a, b in zip(s['sd'][0]['bounds'], [100, 100, 400, 300]))")" "True"
check sketch-popover "$(J "s['sketch_pop']")" "True"
wshot sketch_popover
click $(S "btn('sketch_original')")
check use-original "$(J "(s['shapes'], s['sketch_pop'])")" "(['FreehandShape'], False)"
E "__key(['Control_L','z'])" > /dev/null; nap 0.4
check undo-to-rect "$(J "s['shapes']")" "['RectShape']"
# a sketched straight stroke becomes a line; a scribble stays a drawing
path_drag $(S "img(500,100)") $(S "img(650,160)") $(S "img(800,220)")
check sketch-line "$(J "s['shapes'][-1]")" "LineShape"
path_drag $(S "img(500,400)") $(S "img(540,330)") $(S "img(580,450)") $(S "img(620,320)") $(S "img(660,470)")
check sketch-scribble "$(J "(s['shapes'][-1], s['sketch'])")" "('FreehandShape', None)"
click $(S "btn('draw')")
path_drag $(S "img(100,420)") $(S "img(200,380)") $(S "img(300,470)") $(S "img(400,420)")
check draw-freehand "$(J "(s['shapes'][-1], s['sd'][-1]['npoints'] > 10, s['sketch'])")" "('FreehandShape', True, None)"
wshot sketch_drawn
click $(S "btn('done')"); wait_done
python3 - $WORK/k.png <<'PY'
import cairo, sys
s = cairo.ImageSurface.create_from_png(sys.argv[1]); d = s.get_data(); st = s.get_stride()
def p(x, y): o = y * st + x * 4; return (d[o + 2], d[o + 1], d[o])
red = lambda c: c[0] > 200 and c[1] < 90 and c[2] < 90
def anyred(x0, y0, x1, y1): return any(red(p(x, y)) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1))
def ok(name, cond, extra=''): print('PASS %s' % name if cond else 'FAIL %s %s' % (name, extra))
ok('rect-top-straight', all(anyred(x, 92, x, 108) for x in range(130, 380, 25)))
ok('rect-left', anyred(92, 200, 108, 200))
ok('draw-stroke', anyred(195, 370, 205, 400))
PY

echo "=== Highlight"
mk_png $WORK/h.png 600 400
mlaunch $WORK/h.png
pick spotlight
drag $(S "img(150,100)") $(S "img(450,300)")
check spotlight "$(J "s['shapes']")" "['SpotlightShape']"
wshot spotlight
click $(S "btn('done')"); wait_done
check inside-bright "$(px $WORK/h.png 320 150)" "255,255,255,255"
check outside-dim "$(px $WORK/h.png 50 50)" "115,115,115,255"
app_errors
