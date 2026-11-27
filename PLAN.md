# macshot: macOS screenshots on GNOME Wayland

Goal: reproduce the macOS screenshot experience feature for feature (⌘⇧3, ⌘⇧4, window mode, ⌘⇧5
toolbar and recording, the floating thumbnail, and Markup with crop) on this machine: Ubuntu,
GNOME Shell 50.1 on Wayland, laptop eDP-1 (1920×1200) to the left of a Samsung 34" ultrawide
DP-1 (3440×1440), both at 100% scale.

Status: plan only, nothing implemented. Today's stopgap is Ctrl+Shift+4 →
`~/.local/bin/screenshot-annotate` (Flameshot captures screen 1, Satty edits it). Phase 9 removes it.

Items marked **[verify on a Mac]** are details I'm not certain of. Check them on a real Mac before
building them, because "exactly like macOS" is the whole point.

---

## 1. Feature specification

Mac key names map as ⌘ = the chosen base modifier (see §5, open question 1), ⇧ = Shift,
⌥ = Alt, ⌃ = Ctrl.

### 1.1 ⌘⇧3: capture entire screen

- Captures every display at once, **one file per display**. The second file gets a suffix:
  `Screenshot 2026-11-25 at 10.15.30.png` and `Screenshot 2026-11-25 at 10.15.30 (2).png`
  **[verify on a Mac: suffix format and display order]**.
- Plays the shutter sound and shows the floating thumbnail (§1.5).
- **⌃ variant** (⌘⌃⇧3): copies to the clipboard instead of saving. With several displays, only
  the main display goes to the clipboard **[verify on a Mac]**.
- Output is at physical resolution: a 2× display produces a 2× image.

Acceptance:
- Two monitors give two files, each exactly the monitor's pixel size.
- The ⌃ variant writes no file and the clipboard holds a PNG.
- Neither the floating thumbnail nor any overlay of ours appears in the image.

### 1.2 ⌘⇧4: capture a selection

Pressing the shortcut turns the pointer into a **crosshair**. **The screen is not frozen**: video
keeps playing and windows keep updating until the mouse is released.

**Before dragging:**
- The crosshair shows the pointer's coordinates in a small label at its lower right. They are in
  points, relative to the top-left of the display the pointer is on.
- Moving to another display moves the crosshair there; any display can be the starting one.
- **Esc** cancels with no sound, no file and no thumbnail.
- **Space** switches to window mode (§1.3).

**Dragging:**
- The rectangle runs from the press point to the pointer. The area outside it is lightly dimmed
  and the inside is clear **[verify on a Mac: exact dimming and border look]**.
- The coordinate label changes to the rectangle's **width × height** in points.
- **The rectangle is clamped to the display where the drag started.** It never spans two displays.
- **Modifiers while the button is held:**
  - **Shift**: lock one edge. The axis to lock is chosen by the next movement: horizontal movement
    changes only the width, vertical only the height. Release Shift to unlock.
  - **Option (Alt)**: resize symmetrically around the centre; the press point becomes the centre.
  - **Space** (held): move the whole rectangle without resizing; release Space to resume resizing.
  - Combinations work: Shift+Option means locked axis, symmetric about the centre.
- **Esc** during a drag cancels everything.
- **Releasing the mouse** captures the rectangle. The overlay must be gone from the image.
- A click with no drag, or a zero-size rectangle, captures nothing and keeps crosshair mode
  active **[verify on a Mac]**.

**⌃ variant** (⌘⌃⇧4): the same flow, but the result goes to the clipboard.

Acceptance:
- Coordinates and sizes in the label match the captured image (× scale factor).
- Each modifier behaves as described, including switching mid-drag in any order.
- A drag that wanders onto the other display stays clamped to the first.
- The capture matches the screen content at release time, not at shortcut time.
- At mixed scales (laptop 125%, monitor 100%) the image is exactly the selected area at the
  selected display's physical resolution.

### 1.3 Window mode (⌘⇧4, then Space)

- The pointer becomes a **camera**. Whichever window is under it gets a translucent blue
  highlight that follows the pointer from window to window.
- The dock, the top bar, open menus and popovers can also be picked **[verify on a Mac which
  surfaces count; on GNOME: the top bar, the dock, popup menus]**.
- **Click** captures that window **with its drop shadow** as a PNG with a transparent background,
  even if other windows cover part of it.
- **Option+click** captures it without the shadow.
- **Space** again returns to the crosshair. **Esc** cancels.
- The ⌃ variant copies to the clipboard. The clipboard image keeps its transparency.

Acceptance:
- A partly covered window comes out complete.
- The shadow looks like macOS's: soft, offset downward, on a transparent background.
- Option+click gives a tight, shadow-free image with rounded corners kept as transparency.

### 1.4 ⌘⇧5: toolbar

A floating control bar appears at the bottom centre of the display under the pointer, with:

| Button | Behaviour |
|---|---|
| Capture Entire Screen | The pointer becomes a camera; click a display to capture it. |
| Capture Selected Window | Window mode (§1.3). |
| Capture Selected Portion | Shows an **editable selection rectangle** (dashed border, 8 handles, movable by dragging inside, size label). It starts at the last selection when "Remember Last Selection" is on. |
| Record Entire Screen | Click a display to start recording it. |
| Record Selected Portion | The same editable rectangle; recording covers it. |
| Options ▾ | The menu below. |
| Capture / Record | Performs the chosen action. **Enter** does the same. |
| ✕ | Closes the toolbar. **Esc** too. |

The toolbar itself can be dragged anywhere and remembers its position **[verify on a Mac]**.

**Options menu:**
- **Save to:** Desktop, Documents, Clipboard, Preview (here: the Markup editor), Other Location…
  (a folder chooser; the chosen folder is added to the list). Mail and Messages have no Linux
  equivalent; leave them out.
- **Timer:** None, 5 seconds, 10 seconds. A countdown shows during the wait.
- **Microphone:** None or an input device (recording only).
- **Show Floating Thumbnail**, **Remember Last Selection**, **Show Mouse Pointer**, and for
  recording **Show Mouse Clicks** (a ring drawn around each click). Each is a toggle.

**The save location and these toggles also apply to ⌘⇧3 and ⌘⇧4**, as on macOS.

**Recording:**
- A stop button appears in the top bar while recording. ⌘⌃Esc also stops.
- Recording stops, then the thumbnail of the video appears.
- Output: macOS writes `.mov`; we write the GNOME screencast format (`.webm`, or `.mp4` if
  available) with the name `Screen Recording 2026-11-25 at 10.15.30.<ext>`.

Acceptance:
- Every button and option works, and the settings persist across logouts.
- Remember Last Selection restores both position and size on the same display.
- The timer applies to every capture type.

### 1.5 Floating thumbnail

- After each capture, a thumbnail slides in at the **bottom-right of the display the capture came
  from**, and stays about 5 seconds.
- **The file isn't written until the thumbnail goes away** (timeout, swipe, or the next capture).
  That's why there is a short delay before the file appears on the Desktop on macOS.
- **Hovering** keeps it on screen.
- **Swiping it right** (dragging toward the screen edge) dismisses it and saves immediately.
- **Click** opens Markup (§1.6) for that capture.
- **Drag** it out and drop it into any app (a browser upload field, chat, file manager, an email
  draft) to drop the file there. Dropping it counts as handled: it doesn't also save to the
  Desktop **[verify on a Mac]**.
- **Right-click** menu: Save to Desktop / Documents / Clipboard, Open in Markup, Show in Files,
  Delete, Close.
- **A new capture** while the thumbnail is up commits the previous one and isn't in the new image.
- Several quick captures stack thumbnails upward **[verify on a Mac]**.
- When the thumbnail is turned off, files are written at once.

Acceptance:
- Dragging into Chrome, Slack and Files works, as do every menu entry, hover and swipe.
- The thumbnail never appears in a capture.

### 1.6 Markup editor

Opens from the thumbnail (or "Save to: Preview") in its own window, showing the image with a
toolbar on top.

**Tools:**

| Tool | Behaviour |
|---|---|
| **Crop** | See §1.7. |
| Sketch | Freehand line; a stroke that resembles a shape (rectangle, circle, arrow, star…) snaps to a clean shape, with a popover offering the original stroke instead. |
| Draw | Freehand, pressure-sensitive with a pen. With a mouse it's like Sketch without snapping. |
| Shapes | Line, arrow, rectangle, rounded rectangle, oval, speech bubble, star, polygon, **Highlight** (dims everything outside the shape), **Loupe** (a circular magnifier: one handle for size, one for magnification). |
| Text | A text box; double-click to edit. Font, size, colour, bold/italic/underline, alignment. |
| Signature | Out of scope (no Linux equivalent; skip). |
| Shape style | Line width, dashes, arrowheads, shadow. |
| Border colour / Fill colour | A palette plus a custom colour picker. |
| Rotate left / right | Rotates the whole image 90°. |

**Shape editing:** every shape stays an editable object until Done. Select it to move it, resize
it with handles, or recolour it. Lines and arrows have endpoint handles plus a **green midpoint
handle** that bends them into a curve. Delete or Backspace removes the selected shape. Shift
while drawing constrains to squares, circles and 45° lines. ⌥-drag duplicates.

**Window actions:**
- **Done**: flattens the annotations and saves over the original file (or the clipboard, if
  that's where it was going).
- **Revert**: discards every edit.
- **Undo / Redo**: Ctrl+Z / Ctrl+Shift+Z, unlimited.
- **Delete**: moves the file to the trash.
- **Share**: Copy, Show in Files, Open With… (replacing macOS's share sheet).
- Closing the window without Done asks whether to keep the edits **[verify on a Mac]**.

Acceptance:
- Every tool works, and shapes stay editable until Done.
- Done gives a PNG of the cropped size with annotations at full resolution, with no blur from
  scaling.

### 1.7 Crop (Markup)

This is the part the stopgap Satty setup does least well, so in detail:

- The **Crop** button puts a crop frame on the image with **8 handles** (corners and edge midpoints).
- Drag a handle to resize. Drag inside to move the frame. **Shift** while dragging a corner keeps
  the aspect ratio.
- Everything outside the frame is dimmed. The frame shows the size in pixels **[verify on a Mac]**.
- **Enter** or clicking Crop again applies the crop. **Esc** cancels the crop only.
- The crop is non-destructive until Done: Revert or Undo brings the full image back, and
  annotations outside the crop survive Undo.
- The crop is clamped to the image and can't go below 1×1 px.
- Edges snap to the image borders when within a few pixels.
- Cropping a rotated image crops in the rotated frame.
- Done writes only the cropped pixels.

### 1.8 Output and settings

**Naming:** `Screenshot YYYY-MM-DD at HH.MM.SS.png` in 24-hour local time, with a `(n)` suffix
on collisions. The prefix and the inclusion of the date are configurable.

**Settings** (macOS's `defaults write com.apple.screencapture` keys, here a GSettings schema):

| Key | Default | Values |
|---|---|---|
| `location` | `~/Desktop` | any folder |
| `type` | `png` | png, jpg, tiff, pdf (heic only if a library is available) |
| `disable-shadow` | false | window captures without a shadow |
| `name` | `Screenshot` | file prefix |
| `include-date` | true | include the date and time in the name |
| `show-thumbnail` | true | |
| `remember-selection` | true | |
| `show-cursor` | false | |
| `timer` | 0 | 0, 5, 10 |
| `sound` | true | |
| `keybindings` | §5 | one key per action |

**Shutter sound** plays at capture time, not save time, using the system sound player
(muted with system sound).

---

## 2. Constraints learned while building the stopgap

- **Ordinary apps can't do this on GNOME Wayland.** A normal client can't read the global pointer
  position (Flameshot's "screen under the cursor" always fell back to screen 0), can't list or
  target other windows, and can't draw an overlay on only one monitor (GNOME has no layer-shell).
  Flameshot's overlay always spans every monitor, and `--region` left it unusable here.
- **Capture via the portal is slow and gated.** `org.freedesktop.portal.Screenshot` works only from a
  trusted scope (`systemd-run --user`), returns the whole desktop, and adds latency. `grim` doesn't
  work on GNOME.
- **Mixed scaling breaks third-party capture.** With the laptop at 125% and the monitor at 100%,
  Flameshot's images came out cropped or zoomed. The real tool must handle mixed and fractional
  scaling.
- **Our own overlays show up in screenshots** taken by other means. The overlay must be hidden
  before capturing.

---

## 3. Architecture

### 3.1 Components

1. **GNOME Shell extension (GJS)**: everything that has to see the whole desktop. It runs inside
   the compositor and so has what an app lacks:
   - `global.get_pointer()` and `Main.layoutManager.monitors` for the display under the pointer
   - Per-monitor `St`/`Clutter` actors for the crosshair, selection, window highlight and toolbar
   - `global.get_window_actors()` / `Meta.Window` for window mode
   - `Shell.Screenshot`: `screenshot_area`, `screenshot_window`, `screenshot` (full)
   - `Shell.Screencast` (D-Bus `org.gnome.Shell.Screencast`) for recording
   - `Main.wm.addKeybinding` for the shortcuts
   - `St.Clipboard` for the clipboard variants
   - `global.display.get_sound_player()` for the shutter sound

   GNOME's own screenshot UI, `js/ui/screenshot.js` in gnome-shell, is built the same way. Read it
   first: it already solves overlay grabs, per-monitor geometry and capturing without the overlay.

2. **macshot-app (GTK4 + libadwaita, separate process)** for the **floating thumbnail** and
   **Markup**. A crash in the editor can't take the shell down, and as a real GTK window the
   thumbnail gets native drag-and-drop to other apps, which is hard to do from a shell actor.
   - Wayland apps can't place their own windows. The extension recognises the thumbnail window by
     its app ID and moves it to the bottom-right of the right display, keeps it above, and keeps it
     off the taskbar and alt-tab list.
   - Language: Python + PyGObject (quick to build) or Rust + gtk4-rs (Satty is Rust, so code is
     reusable). Decide in phase 0.

### 3.2 Data flow

```
shortcut ─► extension: overlay on monitor under pointer ─► user selects
        └─► hide overlay, wait one frame ─► Shell.Screenshot ─► PNG bytes in memory
            ├─ clipboard variant ─► St.Clipboard ─► done
            └─ file variant ─► write temp file ─► D-Bus call to macshot-app: ShowThumbnail(path, monitor)
                 macshot-app: thumbnail window ─► (timeout|swipe|next capture) ─► move to final name
                                                ├─► click ─► Markup window ─► Done ─► overwrite
                                                └─► drag ─► GTK DnD of the file
```

- **D-Bus interface** `io.github.fineanmol.Macshot` (session bus), served by macshot-app and started
  on demand with a D-Bus service file. Methods: `ShowThumbnail(s path, s final_path, i monitor)`,
  `OpenMarkup(s path)`, `CommitPending()`. Signal: `ThumbnailWindowReady(s window_title)` so the
  extension can position the window.
- Settings: one GSettings schema shipped with the extension, read by both components.

### 3.3 Repository layout

```
macshot/
  extension/                  # macshot@fineanmol
    metadata.json
    extension.js              # enable/disable, keybindings
    capture.js                # Shell.Screenshot wrappers, scale handling, naming
    selection.js              # ⌘⇧4 crosshair + drag + modifiers
    windowPicker.js           # window mode, highlight, shadow compositing
    toolbar.js                # ⌘⇧5 bar, options menu, editable rectangle
    recorder.js               # Shell.Screencast
    thumbnailPlacer.js        # finds and positions the macshot-app thumbnail window
    prefs.js                  # libadwaita preferences page
    schemas/org.gnome.shell.extensions.macshot.gschema.xml
  app/                        # macshot-app
    thumbnail/                # floating thumbnail window, DnD, swipe, menu
    markup/                   # editor: canvas, tools, shapes model, crop, undo stack
    dbus/                     # service implementation + .service file
  tests/
  Makefile                    # install, uninstall, nested-shell, pack
  PLAN.md
```

### 3.4 Hard problems and the planned approach

| Problem | Approach |
|---|---|
| The screen must stay live during ⌘⇧4 | Unlike GNOME's built-in tool, don't capture first. Draw the overlay over the live screen; on release, hide it, wait for the next frame (`Meta.Laters`), then `screenshot_area`. |
| Window shadow | `screenshot_window` gives the window without a shadow. Composite a macOS-like shadow ourselves with Cairo onto a transparent canvas (tune offset, blur and opacity against a real Mac screenshot). |
| Partly covered windows | `screenshot_window` renders the window actor itself, so covering windows shouldn't matter. Confirm in phase 0. |
| Mixed and fractional scaling | Do all geometry in logical coordinates per monitor; convert with the monitor's scale only when reading pixels. Test at 100/125 and 100/150. |
| Live coordinate label at 60 fps | One `St.Label` repositioned on motion events; no relayout of the whole overlay. |
| Thumbnail drag-and-drop | Use GTK's `Gtk.DragSource` with a `Gdk.FileList` and a `text/uri-list` fallback. |
| Placing the thumbnail window | The extension watches `window-created`, matches the app ID, then `move_frame` and `make_above`. Hide it from alt-tab with a window-type check in the extension. |
| Shortcut conflicts | Unbind GNOME's `show-screenshot-ui` / `show-screen-recording-ui` when the extension enables, restore them on disable. |
| Sketch shape recognition | Start with a simple $1-recogniser-style matcher (rectangle, ellipse, arrow, line, star). It's nice to have and can ship later. |

---

## 4. Phases

Each phase ends usable and with its acceptance criteria from §1 met.

0. **Spike (1 day).**
   - Minimal extension: a keybinding grabs a rectangle on the monitor under the pointer and saves it.
   - Measure: latency from release to file, overlay absent from the image, mixed-scale correctness,
     a partly covered window via `screenshot_window`.
   - Spike thumbnail window placement and DnD out of GTK4 on GNOME 50.
   - Pick the app language.
1. **Foundations.** Repo layout, Makefile, settings schema, prefs page, naming, shutter sound,
   nested-shell dev loop.
2. **⌘⇧3** (§1.1), with clipboard variant.
3. **⌘⇧4 selection** (§1.2): crosshair, labels, drag, every modifier, clamping, Esc, clipboard variant.
4. **Window mode** (§1.3), including shadow compositing.
5. **Floating thumbnail** (§1.5): the D-Bus service, placement, deferred save, hover, swipe, click,
   drag-and-drop, menu, stacking.
6. **Markup v1**: canvas, Crop (§1.7) complete, arrow, rectangle, oval, line, text, highlighter,
   colours, undo/redo, Done, Revert.
7. **Markup v2**: remaining shapes (speech bubble, star, polygon, Highlight, Loupe), curved arrows,
   Sketch recognition, rotate, Share menu.
8. **⌘⇧5** (§1.4): toolbar, editable rectangle, Options, timer, Remember Last Selection, recording
   with mouse-click rings, top-bar stop button.
9. **Ship.** `make install`, remove the stopgap (Ctrl+Shift+4 binding, `screenshot-annotate`, Satty,
   Swappy) and restore any unbound GNOME shortcuts on uninstall.

---

## 5. Open questions

1. **Key mapping.** Super+Shift+3/4/5 (⌘ = Super, ⌃ variant = Super+Ctrl+Shift) or the current
   Ctrl+Shift+3/4/5 (then the clipboard variant needs another modifier, e.g. Ctrl+Shift+Alt)?
   Super+Shift+S is GNOME's screenshot UI today.
2. Default save location: `~/Desktop` (macOS) or `~/Pictures/Screenshots`?
3. App language: Python (faster to build) or Rust (reuse Satty code)?
4. Recording format: `.webm` (GNOME default) or `.mp4`?
5. Personal use only, or publish on extensions.gnome.org (which means following its review rules)?

---

## 6. Testing

- **Unit tests** (plain GJS or the app's test runner): selection maths (each modifier, clamping,
  scale conversion), file naming and collisions, crop maths, shape hit-testing, the undo stack.
- **Manual checklist** per phase, on: laptop only; laptop + monitor; monitor to the left and to the
  right; mixed scale 100/125; fractional 150%; a video playing (live screen check).
- **Comparison against a real Mac** for the shadow, dimming, label positions, thumbnail timing and
  the Markup crop frame: take reference screenshots and compare side by side.
- **Dev loop:** a nested shell (`dbus-run-session gnome-shell --devkit --wayland`, GNOME 49+), so a
  bad build doesn't end the session. Extension logs via `journalctl --user -f -o cat /usr/bin/gnome-shell`.
