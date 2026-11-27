# Headless end-to-end harness

Runs a real GNOME Shell 50 headless with two virtual monitors (3440×1440 at x=0, 1920×1200 at
x=3440), fully isolated from the desktop session: its own D-Bus session, dconf
(`XDG_CONFIG_HOME`), runtime dir and data dir (built per run, linking the real
`extension/`, so edits apply on the next run). A test-only helper extension turns on unsafe mode
so `org.gnome.Shell.Eval` works and exposes Clutter/GLib/Gio/Meta/Shell/St/Main on globalThis.

    tests/e2e/run-test.sh NAME path/to/test.sh      # TIMEOUT=secs (default 120)

- Before the test starts, `shell.sh` turns hot corners off (absolute pointer jumps would hit the
  corner's barrier and open the overview), waits for startup-complete (keybindings are dropped
  while `Main.actionMode` is NONE) and closes the overview the headless shell starts in.
  `setup_input` warms the new virtual pointer up with a few moves (its first absolute motion can
  land in the wrong place) and leaves it at 960,600.
- NAME must be unique per concurrent run (it names the run dir and runtime dir).
- Run dir: `$MACSHOT_TMP/macshot-e2e/run-NAME/` (default `MACSHOT_TMP=/tmp/macshot-$UID`) — `shell.log` (gnome-shell + JS errors),
  `test.out`, `Desktop/` (the macshot save location), `rt/` (runtime dir; temp captures in rt/macshot).
- In the test script: `source $HARNESS/lib.sh`, then `setup_input` and use
  `E "js"` (Eval), `__key(['Control_L','Shift_L','4'])`, `__keydown/__keyup('Shift_L')`,
  `__move(x,y)`, `__btn(true|false)`, `nap 0.5`, `files` (lists Desktop with PNG sizes).
  Settings: `GSETTINGS_SCHEMA_DIR=$MACSHOT_ROOT/extension/schemas gsettings set org.gnome.shell.extensions.macshot KEY VALUE`
  (inside the test script only — it is isolated there).
- GTK apps launched from a test script need `WAYLAND_DISPLAY=wl-macshot` (already in the
  environment of the D-Bus activation for macshot-app).
- To see the screen: `E "..."` with `Shell.Screenshot` to write a PNG into `$WORK`, then view it.
- If the output says `REAL DCONF CHANGED`, isolation broke: stop and report.

Never run gsettings/dconf, gnome-extensions, or gdbus against the real session outside this harness.
