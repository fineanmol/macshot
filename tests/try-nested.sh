#!/bin/bash
# Try macshot without logging out: a nested GNOME Shell in a window on your desktop.
# Needs: sudo apt install mutter-dev-bin   (provides /usr/libexec/mutter-devkit)
#
# Isolation: its own D-Bus session, dconf (XDG_CONFIG_HOME) and runtime dir, so it can't change
# your real settings or sockets. Only the host Wayland, PipeWire and Pulse sockets are linked in
# (to show the window and to allow recording). Captures save to your real ~/Desktop.
# Click inside the nested window before pressing shortcuts. Close the window to stop it.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
[ -x /usr/libexec/mutter-devkit ] || { echo "Install first: sudo apt install mutter-dev-bin"; exit 1; }
make -C "$ROOT" schemas >/dev/null

BASE=${MACSHOT_TMP:-/tmp/macshot-$(id -u)}
W=$BASE/macshot-try; RT=$BASE/msrt-try
rm -rf "$W" "$RT"; mkdir -p "$W/cfg" "$RT"; chmod 700 "$RT"
D=$W/data; mkdir -p "$D/gnome-shell/extensions" "$D/dbus-1/services"
ln -s "$ROOT/extension" "$D/gnome-shell/extensions/macshot@fineanmol"
printf '[D-BUS Service]\nName=io.github.fineanmol.Macshot\nExec=%s/app/macshot-app --gapplication-service\n' \
  "$ROOT" > "$D/dbus-1/services/io.github.fineanmol.Macshot.service"
HOST_RT=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
for s in "${WAYLAND_DISPLAY:-wayland-0}" pipewire-0 pulse; do
  [ -e "$HOST_RT/$s" ] && ln -s "$HOST_RT/$s" "$RT/$s"
done

dconf dump /org/gnome/shell/extensions/macshot/ > "$W/macshot.ini" 2>/dev/null || true

cat > "$W/inner.sh" <<'EOF'
#!/bin/bash
gsettings set org.gnome.shell enabled-extensions "['macshot@fineanmol']"
gsettings set org.gnome.shell welcome-dialog-last-shown-version '999'
gsettings set org.gnome.desktop.interface enable-hot-corners false
# Your own macshot settings (shortcuts, save folder), copied read-only from the real session.
[ -s "$WORK/macshot.ini" ] && dconf load /org/gnome/shell/extensions/macshot/ < "$WORK/macshot.ini"
(for i in $(seq 1 60); do gdbus introspect --session -d org.gnome.Shell -o / >/dev/null 2>&1 && break; sleep 0.5; done
 dbus-update-activation-environment WAYLAND_DISPLAY=wl-macshot-try XDG_SESSION_TYPE=wayland
 WAYLAND_DISPLAY=wl-macshot-try gnome-text-editor >/dev/null 2>&1 &) &
exec gnome-shell --devkit --wayland --no-x11 --wayland-display=wl-macshot-try
EOF
chmod +x "$W/inner.sh"

echo "Starting nested GNOME Shell (log: $W/shell.log)…"
env -i HOME="$HOME" USER="$USER" LANG="${LANG:-en_US.UTF-8}" PATH=/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin \
  XDG_RUNTIME_DIR="$RT" WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-0}" \
  XDG_CONFIG_HOME="$W/cfg" XDG_CACHE_HOME="$W/cache" XDG_DATA_HOME="$D" \
  XDG_DATA_DIRS=/usr/local/share:/usr/share XDG_CURRENT_DESKTOP=GNOME GIO_USE_VFS=local \
  MACSHOT_ROOT="$ROOT" WORK="$W" \
  dbus-run-session -- "$W/inner.sh" > "$W/shell.log" 2>&1
echo "Nested shell closed. macshot lines from its log:"
grep -iE 'macshot|JS ERROR' "$W/shell.log" || echo "(none)"
