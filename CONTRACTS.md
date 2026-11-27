# macshot build contracts

Shared decisions and interfaces for the parallel build of PLAN.md phases 1–6. Every builder must
stick to these; anything not here belongs to the module's owner.

## Decisions (PLAN.md §5)

1. **Keys:** ⌘ = Ctrl. ⌘⇧3 = Ctrl+Shift+3, ⌘⇧4 = Ctrl+Shift+4, the ⌃ clipboard variants add Alt
   (Ctrl+Alt+Shift+3/4). ⌘⇧5 = Ctrl+Shift+5. All live in GSettings.
   Inside the ⌘⇧4 overlay, the Mac's Option key is Alt.
   Super+Shift+N and Ctrl+Super+N are taken by the Ubuntu dock, so don't use those.
2. **Save location:** `~/Desktop` (macOS default), configurable.
3. **App language:** Python 3 + PyGObject (GTK 4.22, libadwaita 1.9). 
4. **Recording:** `.webm`.
5. **Distribution:** source on GitHub; extensions.gnome.org is a possible later step.

## Environment

GNOME Shell 50.1, gjs 1.88, Wayland. eDP-1 1920×1200 left, DP-1 3440×1440 right, both 100%.
GNOME Shell's own source for reference: extract it with
`gresource extract /usr/lib/gnome-shell/libshell-18.so /org/gnome/shell/ui/screenshot.js`
(also `main.js`, `layout.js`, `windowManager.js`, `dnd.js`, `extensions/extension.js`).

When developing, never test against your live session: use `make check`, `make test`, the isolated
headless harness in `tests/e2e/`, or `make try`.

## Files and owners

```
extension/                     # macshot@fineanmol (ESM, GNOME 45+ extension API)
  metadata.json                # fixed
  schemas/…gschema.xml         # fixed; ask the orchestrator before adding keys
  extension.js                 # [A] enable/disable, keybindings, wiring
  settings.js                  # [A] typed getters over this.getSettings()
  naming.js                    # [A] pure: file name + collision suffix
  capture.js                   # [A] Shell.Screenshot wrappers, sound, clipboard, temp files, D-Bus client
  selectionMath.js             # [A] pure: rectangle maths for every modifier + clamping (no gi imports)
  selection.js                 # [A] ⌘⇧4 overlay actors and event handling
  windowPicker.js              # [B] window mode (Space toggles from selection.js)
  shadow.js                    # [B] Cairo shadow compositing for window captures
  thumbnailPlacer.js           # [B] places macshot-app thumbnail windows
  prefs.js                     # [A] Adw preferences page
app/
  macshot-app                  # [C] executable entry (python3), Adw.Application id io.github.fineanmol.Macshot
  macshot/__init__.py
  macshot/application.py       # [C] Adw.Application, D-Bus service, routing
  macshot/settings.py          # [C] Gio.Settings wrapper (schema dir from extension install)
  macshot/thumbnail/           # [C] floating thumbnail windows, DnD, swipe, menu, deferred save
  macshot/markup/              # [D] Markup editor: canvas, crop, shapes, undo
  data/io.github.fineanmol.Macshot.xml          # fixed D-Bus interface
  data/io.github.fineanmol.Macshot.service.in   # fixed D-Bus activation file
tests/extension/               # [A][B] gjs unit tests: `gjs -m tests/extension/run.js`
tests/app/                     # [C][D] unittest: `python3 -m unittest discover -s tests/app`
Makefile                       # orchestrator
```

## Cross-module interfaces

### selection.js → windowPicker.js
`windowPicker.js` exports `class WindowPicker` with
`constructor({settings, capture, onDone})`, `open(monitorIndex)`, `close()`, and emits nothing;
it calls `onDone(result)` where result is `null` (cancelled) or `'selection'` (Space pressed: go
back to crosshair). Selection mode calls `new WindowPicker(...).open()` on Space before dragging,
and reopens itself when `onDone('selection')`. Clipboard variant passes through `capture`.

### capture.js (owned by A, used by A and B)
```js
export class Capturer {
  constructor(extension)             // reads settings
  async captureArea(x, y, w, h, {clipboard, monitor})     // logical stage coords
  async captureMonitor(monitorIndex) // returns Uint8Array PNG
  async captureScreens({clipboard})  // ⌘⇧3: one file per monitor
  async captureWindow(metaWindow, {clipboard, shadow, monitor})  // B supplies shadow via shadow.js
  async deliver(pngBytes, {clipboard, monitor})  // common tail: sound, clipboard or temp file + ShowThumbnail/direct save
  destroy()
}
```
`deliver`: plays the shutter (`global.display.get_sound_player().play_from_theme('screen-capture', …)`)
when `sound` is on; clipboard → `St.Clipboard.get_default().set_content(St.ClipboardType.CLIPBOARD, 'image/png', GLib.Bytes)`;
file → compute final path with naming.js; if `show-thumbnail` write a temp file in
`$XDG_RUNTIME_DIR/macshot/` and call `ShowThumbnail(temp, final, monitor)` over D-Bus
(fall back to direct save if the call fails), otherwise write `final` directly.
Before every capture, call `CommitPending()` (fire-and-forget, ignore errors).

### naming.js
`fileName({prefix, includeDate, date, ext, index})` → `"Screenshot 2026-11-25 at 10.15.30.png"`,
`index` (1-based display number when >1) → `" (2)"` suffix. `uniquePath(dir, base, existsFn)` adds
` (n)` on collision. Pure; `date` is a JS Date.

### thumbnailPlacer.js ↔ macshot-app
The app titles each thumbnail window `macshot-thumbnail-<n>` and emits
`ThumbnailWindowReady(title, monitor, stack_index)`. The extension listens to
`global.display` `window-created`, matches `wm_class == 'io.github.fineanmol.Macshot'` and the
title prefix, then moves it to the bottom-right of `monitor` with a 16 px margin, stacked upward by
`stack_index`, `make_above()`, and skips it in alt-tab/taskbar
(`window.skip_taskbar` is read-only in Meta; use `Main.wm` / `Meta.Window` APIs available in 50,
or `global.display` focus filtering — check the reference source). Thumbnails are excluded from
captures because capture.js calls CommitPending first and the app hides thumbnails on commit; also
pass them to nothing else.

Markup windows (title `Markup — <file>`) are ordinary windows; no placement.

### macshot-app thumbnail behaviour (C)
Deferred save per PLAN §1.5: file moves from temp to final on timeout (`thumbnail-timeout`),
swipe right, CommitPending, or "Save to…" menu items. Hover pauses the timer. Click → opens
Markup (D) on the *temp* file; Markup's Done writes back and then the thumbnail commits.
Drag → `Gtk.DragSource` with `Gdk.FileList` of a copy named like the final file (in the temp
dir, so the receiver sees a nice name); a completed drop counts as handled and nothing is saved to
`final_path`. A cancelled drag leaves the thumbnail up.

### Markup editor (D)
`macshot.markup.open_markup(app, path, on_done)`; `on_done(saved: bool)`. Pure model in
`markup/model.py` (shapes, crop rect, rotation, undo stack) with no Gtk imports so it's unit
testable; rendering with Cairo/`Gtk.Snapshot`; output with GdkPixbuf/Cairo at full resolution.
Scope for this build = PLAN §6 "Markup v1": Crop (§1.7 complete), arrow, rectangle, oval, line,
text, highlighter, colours, line width, undo/redo, Done, Revert, Delete.

## Dev commands
- `make check` – syntax-checks every extension .js as an ES module without loading shell-only
  `gi://` modules (Shell, Meta, St, Clutter aren't importable outside gnome-shell). Owner A writes
  `tests/extension/syntax.sh`; any working method is fine. Plus `python3 -m py_compile` on every
  app file.
- `make test` – gjs pure-module tests + python unittests.
- `make install` – compile schema, symlink extension to `~/.local/share/gnome-shell/extensions/macshot@fineanmol`,
  install app launcher to `~/.local/bin/macshot-app` and the D-Bus service file to
  `~/.local/share/dbus-1/services/`. Does not enable anything.
