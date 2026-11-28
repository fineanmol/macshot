# macshot

macOS-style screenshots for GNOME on Wayland: ⌘⇧3, ⌘⇧4 (with window mode), the ⌘⇧5 toolbar with
screen recording, the floating thumbnail, and a Markup editor with crop — built to behave like the
macOS screenshot tool, feature for feature.

It is a GNOME Shell extension (the parts that need the whole desktop: overlays, capture, recording)
plus a small GTK 4 / libadwaita app (the floating thumbnail and Markup).

![Ctrl+Shift+4, drag a selection, click the floating thumbnail, crop in Markup, Done](docs/demo.gif)

> Status: early. Every feature below is built and covered by automated end-to-end tests that drive a
> real headless GNOME Shell, but it has had little use on real desktops yet. Bug reports welcome.
> See [STATUS.md](STATUS.md) for the item-by-item comparison with macOS.

## Features

| macOS | macshot default | What it does |
|---|---|---|
| ⌘⇧3 | Ctrl+Shift+3 | Capture every display, one file per display |
| ⌘⇧4 | Ctrl+Shift+4 | Crosshair with live coordinates; drag to capture. The screen keeps updating while you select. Mid-drag: **Shift** locks an axis, **Alt** (⌥) resizes around the centre, **Space** (held) moves the selection. Clamped to the display where you started. |
| ⌘⇧4, Space | Ctrl+Shift+4, Space | Window mode: blue highlight follows the window under the pointer; click captures the whole window (even if covered) with a soft macOS-like shadow on a transparent background, **Alt+click** without the shadow. Works for the top bar, dock and open menus too. |
| ⌘⌃⇧3 / ⌘⌃⇧4 | Ctrl+Alt+Shift+3 / 4 | Same captures, to the clipboard |
| ⌘⇧5 | Ctrl+Shift+5 | Toolbar: capture screen / window / portion, record screen / portion; editable selection with 8 handles that remembers the last one; Options: save to Desktop, Documents, Clipboard, Preview (Markup) or another folder, timer (5 / 10 s), microphone, show thumbnail, show pointer, show clicks |
| ⌘⌃Esc | Ctrl+Alt+Esc | Stop recording (there's also a stop button with elapsed time in the top bar) |

**Floating thumbnail** — slides in at the bottom-right of the display you captured; the file is saved
when it goes away. Hover to keep it, swipe right to save now, click to open Markup, drag it into any
app, right-click for Save to… / Show in Files / Delete. Recordings get a poster frame and a play badge.

**Markup** — Crop (8 handles, Shift keeps aspect, snaps to edges, undoable until Done), Sketch (rough
strokes become clean shapes), Draw, line, arrow (curvable), rectangle, rounded rectangle, oval,
speech bubble, star, polygon, Highlight, Loupe, text with font/size/style/alignment, border and fill
colours, line style (width, dashes, arrowheads, shadow), rotate, undo/redo, Revert, Share (Copy, Show
in Files, Open With…), Done.

Files are named like macOS: `Screenshot 2026-11-25 at 10.15.30.png`,
`Screen Recording 2026-11-25 at 10.15.30.webm`, saved to `~/Desktop` by default.

## Requirements

- GNOME Shell 50 on Wayland (other versions are untested)
- Python 3 with PyGObject, GTK 4, libadwaita 1.x (`gir1.2-gtk-4.0 gir1.2-adw-1`)
- GStreamer for recording thumbnails (`gir1.2-gstreamer-1.0`), PipeWire for recording
- Optional: `python3-gi-cairo` for nicer text rendering in Markup, `zenity` for the folder picker

## Install

```sh
git clone https://github.com/fineanmol/macshot.git
cd macshot
make install          # links the extension, the app launcher and its D-Bus service into ~/.local
```

Log out and back in (Wayland only loads new extensions at login), then:

```sh
gnome-extensions enable macshot@fineanmol
```

Settings: `gnome-extensions prefs macshot@fineanmol`. Shortcuts can be changed with
`dconf write /org/gnome/shell/extensions/macshot/<key> "['<Control><Shift>4']"`
(keys: `capture-screen`, `capture-screen-clipboard`, `capture-selection`,
`capture-selection-clipboard`, `show-toolbar`, `stop-recording`).

Uninstall: `make uninstall`.

### Try it without logging out

`make try` opens a nested GNOME Shell in a window (needs `sudo apt install mutter-dev-bin`), fully
isolated from your session, with macshot enabled and your macshot settings copied in.

## Development

```sh
make check     # syntax-check every extension module and the app
make test      # unit tests (gjs + Python unittest)
tests/e2e/run-test.sh NAME tests/e2e/core_select.sh   # one end-to-end test
```

The end-to-end tests start a real headless GNOME Shell with two virtual monitors in its own D-Bus
session, dconf and runtime dir, drive it with virtual keyboard and pointer devices, and compare the
saved images pixel for pixel. See [tests/e2e/README.md](tests/e2e/README.md).

Design: [PLAN.md](PLAN.md) (the spec), [CONTRACTS.md](CONTRACTS.md) (module boundaries and
interfaces), [STATUS.md](STATUS.md) (what's done).

## Known gaps

- HiDPI and mixed-scale setups are implemented but untested.
- The toolbar hides while you pick a window (macOS keeps it visible).
- Image formats: PNG and JPG only.
- Signature (Markup) and Mail/Messages sharing have no Linux equivalent and are left out.

## License

GPL-2.0-or-later. See [LICENSE](LICENSE).
