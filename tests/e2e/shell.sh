#!/bin/bash
# Runs inside the isolated dbus session (see run-test.sh).
gsettings set org.gnome.shell enabled-extensions "['unsafe@macshot-test','macshot@fineanmol']"
# Absolute virtual-pointer jumps hit the hot corner's pressure barrier and open the overview.
gsettings set org.gnome.desktop.interface enable-hot-corners false
[ -f $XDG_CONFIG_HOME/dconf/user ] || { echo "ABORT: dconf not isolated" > $WORK/test.out; exit 1; }
GSETTINGS_SCHEMA_DIR=$MACSHOT_ROOT/extension/schemas gsettings set org.gnome.shell.extensions.macshot location "$WORK/Desktop"
gnome-shell --headless --wayland --no-x11 --wayland-display=wl-macshot \
  $(for m in ${MONITORS:-1920x1200 3440x1440}; do printf -- "--virtual-monitor %s " $m; done) > $WORK/shell.log 2>&1 &
PID=$!
(for i in $(seq 1 40); do gdbus introspect --session -d org.gnome.Shell -o / >/dev/null 2>&1 && break; python3 -c "import time; time.sleep(0.3)"; done; dbus-update-activation-environment WAYLAND_DISPLAY=wl-macshot XDG_SESSION_TYPE=wayland)
for i in $(seq 1 60); do
  out=$(gdbus call --session -d org.gnome.Shell -o /org/gnome/Shell -m org.gnome.Shell.Extensions.GetExtensionInfo macshot@fineanmol 2>/dev/null)
  echo "$out" | grep -q "'state': <1.0>" && break
  python3 -c 'import time; time.sleep(0.5)'
done
# Keybindings only fire once Main.actionMode leaves NONE ('startup-complete'), and the headless
# shell starts in the overview (it holds a modal grab), so wait for both before the test runs.
EV() { gdbus call --session -d org.gnome.Shell -o /org/gnome/Shell -m org.gnome.Shell.Eval "$1" 2>/dev/null; }
for i in $(seq 1 50); do EV "Main.layoutManager._startingUp" | grep -q "'false'" && break; python3 -c 'import time; time.sleep(0.2)'; done
ok=0; for i in $(seq 1 30); do
  if EV "Main.overview.hide(); Main.overview.visible || Main.overview.animationInProgress || Main.modalCount > 0" | grep -q "'false'"; then
    ok=$((ok+1)); [ $ok -ge 3 ] && break
  else ok=0; fi
  python3 -c 'import time; time.sleep(0.3)'
done
{ echo "macshot: $(echo "$out" | grep -o "'state': <[0-9.]*>\|'error': <[^>]*>" | tr '\n' ' ')"
  bash "$TEST"; } > $WORK/test.out 2>&1
kill $PID; wait $PID 2>/dev/null
