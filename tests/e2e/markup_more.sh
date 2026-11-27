# Markup: big image scaled to fit (crop maths at scale < 1), Shift keeps aspect, Crop button
# applies; rotate + double-click applies crop; text via keyboard; oval/line/highlighter.
source $HARNESS/lib.sh; source $HARNESS/markup_lib.sh
setup_input
RED="238,40,40,255"; WHITE="255,255,255,255"
echo "=== big.png 3000x2000"
mk_png $WORK/big.png 3000 2000
launch $WORK/big.png
echo "frame $(frame) transform $(J "s['t']") area $(J "s['area']")"
shot big_open
click $(S "btn('crop')")
drag $(S "img(3000,2000)") $(S "img(2000,1500)")
C1=$(J "s['crop']"); echo "crop after se drag: $C1"
check big-se-near "$(J "abs(s['crop'][2]-2000)<=4 and abs(s['crop'][3]-1500)<=4")" "True"
E "__keydown('Shift_L')" > /dev/null
drag $(S "img(0,0)") $(S "img(500,200)")
E "__keyup('Shift_L')" > /dev/null; nap 0.3
C2=$(J "s['crop']"); echo "crop after shift nw drag: $C2"
check big-aspect "$(python3 -c "a=$C1;b=$C2;print(abs(a[2]/a[3]-b[2]/b[3])<0.01)")" "True"
check big-anchor "$(python3 -c "a=$C1;b=$C2;print((a[0]+a[2],a[1]+a[3])==(b[0]+b[2],b[1]+b[3]))")" "True"
click $(S "btn('crop')")     # Crop again applies
check crop-btn-applies "$(J "(s['cropping'], s['out'] == $C2)")" "(False, True)"
shot big_cropped
WANT=$(J "'%dx%d' % (s['out'][2], s['out'][3])")
click $(S "btn('done')"); wait_done
check big-out-size "$(pngsize $WORK/big.png)" "$WANT"

echo "=== r.png rotate + double-click applies crop"
mk_png $WORK/r.png 800 500
launch $WORK/r.png
click $(S "btn('rotr')")
check rotated "$(J "s['out']")" "[0, 0, 500, 800]"
shot rotated
click $(S "btn('crop')")
drag $(S "img(500,800)") $(S "img(400,600)")
P=$(S "img(200,300)"); E "__move($P)"; nap 0.2
E "__btn(true)"; nap 0.05; E "__btn(false)"; nap 0.05; E "__btn(true)"; nap 0.05; E "__btn(false)"; nap 0.6
# drag targets are whole stage px at scale ~0.65, so allow 2 image px
check dblclick-applies "$(J "(s['cropping'], s['out'][:2], abs(s['out'][2]-400)<=2, abs(s['out'][3]-600)<=2)")" "(False, [0, 0], True, True)"
WANT=$(J "'%dx%d' % (s['out'][2], s['out'][3])")
click $(S "btn('done')"); wait_done
check rot-out-size "$(pngsize $WORK/r.png)" "$WANT"
# source blue border: left column of original (x=0) becomes the top row after a right turn
check rot-top-blue "$(px $WORK/r.png 200 0)" "0,0,255,255"

echo "=== t.png text + oval + line + highlighter"
mk_png $WORK/t.png 800 500
launch $WORK/t.png
click $(S "btn('text')")
click $(S "img(150,150)")
for k in H e l l o; do E "__key(['$k'])" > /dev/null; nap 0.05; done
nap 0.3; shot text_editing
check text-typed "$(J "(s['text'], s['editing_text'])")" "('Hello', True)"
E "__key(['Return'])" > /dev/null; nap 0.5
check text-committed "$(J "(s['text'], s['editing_text'], s['shapes'])")" "('Hello', False, ['TextShape'])"
click $(S "btn('oval')"); drag $(S "img(400,100)") $(S "img(600,300)")
click $(S "btn('line')"); drag $(S "img(100,400)") $(S "img(300,400)")
click $(S "btn('highlighter')"); drag $(S "img(450,420)") $(S "img(700,420)")
check shapes4 "$(J "s['shapes']")" "['TextShape', 'OvalShape', 'LineShape', 'HighlighterShape']"
shot shapes4
click $(S "btn('done')"); wait_done
python3 - $WORK/t.png <<'PY'
import cairo, sys
s = cairo.ImageSurface.create_from_png(sys.argv[1]); d = s.get_data(); st = s.get_stride()
def p(x, y): o = y * st + x * 4; return (d[o + 2], d[o + 1], d[o])
red = lambda c: c[0] > 200 and c[1] < 90 and c[2] < 90
n = sum(red(p(x, y)) for x in range(150, 260) for y in range(130, 200))
print('PASS text-pixels (%d red)' % n if n > 50 else 'FAIL text-pixels: %d red px near (150,150)' % n)
print('PASS oval-left' if red(p(400, 200)) else 'FAIL oval-left %s' % (p(400, 200),))
print('PASS oval-corner-empty' if p(405, 105) == (255, 255, 255) else 'FAIL oval-corner %s' % (p(405, 105),))
print('PASS line' if red(p(200, 400)) or red(p(200, 401)) or red(p(200, 399)) else 'FAIL line %s' % (p(200, 400),))
seg = [p(round(215 + (600 - 215) * t), round(175 + (200 - 175) * t)) for t in (0.2, 0.35, 0.5, 0.65)]
print('PASS no-stray-text-path' if not any(red(c) for c in seg) else 'FAIL stray line from text end to oval %s' % seg)
h = p(575, 420)
print('PASS highlighter translucent %s' % (h,) if h[0] > 200 and 100 < h[1] < 250 else 'FAIL highlighter %s' % (h,))
PY
app_errors
