#!/bin/bash
# run-test.sh NAME TESTSCRIPT : runs TESTSCRIPT against a fully isolated headless GNOME Shell
# (own D-Bus session, dconf, runtime dir and data dir). See README.md.
# Env: TIMEOUT (secs, default 120), MACSHOT_TMP (base for run dirs, default /tmp/macshot-$UID).
H=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$H/../.." && pwd); NAME=$1; TEST=$(realpath "$2")
BASE=${MACSHOT_TMP:-/tmp/macshot-$(id -u)}
W=$BASE/macshot-e2e/run-$NAME
RT=$BASE/msrt-$NAME            # short: Wayland socket paths are limited to 108 bytes
rm -rf "$W" "$RT"; mkdir -p "$W/cfg" "$W/cache" "$W/Desktop" "$RT"; chmod 700 "$RT"; ln -sfn "$RT" "$W/rt"

# Per-run data dir: the real extension, the test-only helper, and a D-Bus service for the app.
D=$W/data
mkdir -p "$D/gnome-shell/extensions" "$D/dbus-1/services"
ln -s "$ROOT/extension" "$D/gnome-shell/extensions/macshot@fineanmol"
ln -s "$H/helper/unsafe@macshot-test" "$D/gnome-shell/extensions/unsafe@macshot-test"
printf '[D-BUS Service]\nName=io.github.fineanmol.Macshot\nExec=%s/app/macshot-app --gapplication-service\n' \
  "$ROOT" > "$D/dbus-1/services/io.github.fineanmol.Macshot.service"

DCONF=$HOME/.config/dconf/user
before=$(md5sum "$DCONF" 2>/dev/null | cut -d' ' -f1)
env -i HOME="$HOME" USER="$USER" LANG="${LANG:-en_US.UTF-8}" PATH=/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin \
  XDG_RUNTIME_DIR="$RT" XDG_CONFIG_HOME="$W/cfg" XDG_CACHE_HOME="$W/cache" XDG_DATA_HOME="$D" \
  XDG_DATA_DIRS=/usr/local/share:/usr/share XDG_CURRENT_DESKTOP=GNOME GIO_USE_VFS=local \
  MONITORS="$MONITORS" HARNESS="$H" MACSHOT_ROOT="$ROOT" WORK="$W" NAME="$NAME" TEST="$TEST" \
  timeout "${TIMEOUT:-120}" dbus-run-session -- "$H/shell.sh" > "$W/outer.log" 2>&1
after=$(md5sum "$DCONF" 2>/dev/null | cut -d' ' -f1)
# Any write to the real dconf during the run trips this, including ones the desktop made itself.
[ "$before" != "$after" ] && echo "!!! real dconf changed during the test (check isolation)"
# Stop anything the isolated session left running (e.g. gvfs helpers).
pkill -f "$RT" 2>/dev/null
cat "$W/test.out" 2>/dev/null
