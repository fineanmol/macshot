# Markup v2: draw every new shape with the virtual pointer, Done, check the output pixels.
source $HARNESS/lib.sh; source $HARNESS/mk_lib.sh
setup_input
mk_png $WORK/s.png 1000 640
mlaunch $WORK/s.png
pick roundrect; check tool-roundrect "$(J "s['tool']")" "roundrect"
drag $(S "img(50,50)") $(S "img(250,170)")
pick star;      drag $(S "img(320,40)") $(S "img(480,200)")
pick polygon;   drag $(S "img(560,40)") $(S "img(720,200)")
pick bubble;    drag $(S "img(50,300)") $(S "img(250,400)")
# move the bubble's tail with its green handle
TAIL=$(J "'%d,%d' % tuple(s['sd'][-1]['handles']['tail'])")
drag $(S "img($TAIL)") $(S "img(330,470)")
check tail-moved "$(J "[round(v) for v in s['sd'][-1]['tail']]")" "[330, 470]"
pick loupe;     drag $(S "img(620,420)") $(S "img(620,510)")
check shapes "$(J "s['shapes']")" "['RoundRectShape', 'StarShape', 'PolygonShape', 'BubbleShape', 'LoupeShape']"
check loupe "$(J "(round(s['sd'][-1]['r']), s['sd'][-1]['mag'])")" "(90, 2.0)"
# green magnification handle: drag it to 10 o'clock (-150 deg -> 1.25 + 6.75/6 = 2.375x)
MAG=$(J "'%d,%d' % tuple(s['sd'][-1]['handles']['mag'])")
drag $(S "img($MAG)") $(S "img(542,375)")
check loupe-mag "$(J "abs(s['sd'][-1]['mag'] - 2.375) < 0.1")" "True"
# star points handle: more points
PTS=$(J "'%d,%d' % tuple(s['sd'][1]['handles']['points'])")
E "__key(['Escape'])" > /dev/null; nap 0.2; E "__key(['Escape'])" > /dev/null; nap 0.3
check select-tool "$(J "s['tool']")" "select"
click $(S "img(400,42)")    # select the star by its top point
check star-selected "$(J "s['selected']")" "1"
drag $(S "img($PTS)") $(S "img(330,120)")
check star-points "$(J "s['sd'][1]['points']")" "3"
E "__key(['Control_L','z'])" > /dev/null; nap 0.4
check star-undo "$(J "s['sd'][1]['points']")" "5"
wshot shapes_drawn
click $(S "btn('done')"); wait_done
check size "$(pngsize $WORK/s.png)" "1000x640"
python3 - $WORK/s.png <<'PY'
import cairo, sys
s = cairo.ImageSurface.create_from_png(sys.argv[1]); d = s.get_data(); st = s.get_stride()
def p(x, y): o = y * st + x * 4; return (d[o + 2], d[o + 1], d[o])
red = lambda c: c[0] > 200 and c[1] < 90 and c[2] < 90
def anyred(x0, y0, x1, y1): return any(red(p(x, y)) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1))
def ok(name, cond, extra=''): print('PASS %s' % name if cond else 'FAIL %s %s' % (name, extra))
ok('roundrect-top', anyred(148, 48, 152, 52))
ok('roundrect-corner-rounded', p(52, 52) == (255, 255, 255), p(52, 52))
ok('star-top', anyred(398, 40, 402, 46))
ok('star-centre-empty', p(420, 125) == (255, 255, 255), p(420, 125))
ok('star-notch-empty', p(450, 60) == (255, 255, 255), p(450, 60))
ok('polygon-top', anyred(638, 40, 642, 46))
ok('polygon-bbox-corner-empty', p(565, 45) == (255, 255, 255))
ok('bubble-top', anyred(148, 298, 152, 302))
ok('bubble-tail-tip', anyred(322, 460, 330, 470))
# loupe r=90 at (620,420), mag ~2.375: the grid line x=600 appears at 620-20*m ~ 572
ok('loupe-ring', anyred(708, 418, 712, 422))
row = [p(x, 440) for x in range(500, 700)]
grey = [x for x, c in zip(range(500, 700), row) if c[0] < 235 and abs(c[0] - c[2]) < 10]
ok('loupe-original-line-hidden', p(600, 440)[0] > 235, p(600, 440))
print('INFO loupe grey columns', grey[:10])
ok('loupe-magnified-content', any(abs(x - 572) <= 4 for x in grey), grey[:10])
PY
app_errors
