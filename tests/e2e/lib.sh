# helpers for e2e tests (sourced). E "js" -> eval; KEY combos via virtual keyboard; mouse via virtual pointer.
E() { gdbus call --session -d org.gnome.Shell -o /org/gnome/Shell -m org.gnome.Shell.Eval "$1"; }
nap() { python3 -c "import time; time.sleep($1)"; }
setup_input() {
E "globalThis.__seat = Clutter.get_default_backend().get_default_seat();
globalThis.__kb = __seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
globalThis.__ptr = __seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
globalThis.__t = () => GLib.get_monotonic_time();
globalThis.__key = (syms) => { const ks = syms.map(s => Clutter['KEY_' + s]); for (const k of ks) __kb.notify_keyval(__t(), k, Clutter.KeyState.PRESSED); for (const k of ks.reverse()) __kb.notify_keyval(__t(), k, Clutter.KeyState.RELEASED); return ks.join(',') };
globalThis.__keydown = (s) => __kb.notify_keyval(__t(), Clutter['KEY_'+s], Clutter.KeyState.PRESSED);
globalThis.__keyup = (s) => __kb.notify_keyval(__t(), Clutter['KEY_'+s], Clutter.KeyState.RELEASED);
globalThis.__move = (x,y) => __ptr.notify_absolute_motion(__t(), x, y);
globalThis.__btn = (down) => __ptr.notify_button(__t(), Clutter.BUTTON_PRIMARY, down ? Clutter.ButtonState.PRESSED : Clutter.ButtonState.RELEASED);
'ok'" >/dev/null
# The first absolute motion of a new virtual pointer can land in the wrong place: warm it up.
for p in 10,10 20,20 960,600; do E "__move($p)" >/dev/null; nap 0.1; done
echo "(true, 'ok')"
}
files() { ls -1 "$WORK/Desktop"; for f in "$WORK"/Desktop/*; do [ -f "$f" ] && python3 -c "import struct,sys;d=open(sys.argv[1],'rb').read(24);print(' ',sys.argv[1].split('/')[-1], struct.unpack('>II',d[16:24]) if d[:4]==b'\x89PNG' else 'not png')" "$f"; done; }
