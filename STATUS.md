# macshot status

Feature matrix against PLAN.md §1, as of 2026-11-27. "Done" means built and checked in the
isolated headless GNOME Shell (tests/e2e). Real-desktop use so far is limited.

Legend: **done** · **partial** (works, with a known difference or an untested part) · **missing**

## 1.1 ⌘⇧3: capture entire screen

| Item | Status | Note |
|---|---|---|
| One file per display, `(2)` suffix for the second | done | core_screens, basic: 3440×1440 and 1920×1200 files. Suffix format still [verify on a Mac]. |
| Shutter sound and floating thumbnail | done | Sound via the shell's sound player (`screen-capture` theme sound). Thumbnail per display. |
| ⌃ variant to the clipboard, main display only, no file | done | core_screens S4/S6, wire_capture. |
| Physical resolution (2× display → 2× image) | partial | Coded with the stage scale; the harness only runs at 1×, so HiDPI is untested. |
| No thumbnail or overlay in the image | done | CommitPending plus hiding our windows before the shot. |

## 1.2 ⌘⇧4: capture a selection

| Item | Status | Note |
|---|---|---|
| Crosshair with coordinates label, screen not frozen | done | core_select. |
| Crosshair follows the pointer across displays | done | |
| Esc cancels; Space switches to window mode | done | |
| Dimmed outside, clear inside, W×H label while dragging | done | Exact macOS look still [verify on a Mac]. |
| Clamped to the starting display | done | core_select. |
| Shift (axis lock), Option (symmetric), Space (move), combinations | done | core_select. |
| Release captures; overlay not in image; capture is at release time | done | Pixel-exact comparisons in core_select and wire_capture. |
| Click or zero-size rect captures nothing and keeps crosshair | done | |
| ⌃ variant to the clipboard | done | core_screens S5. |
| Mixed scales (125% + 100%) | partial | Math is in selectionMath (unit-tested); the harness can't run mixed scales. |

## 1.3 Window mode

| Item | Status | Note |
|---|---|---|
| Camera pointer, blue highlight following the window under it | done | win_window. |
| Top bar, dock and open shell menus pickable | done | windowPicker.js lists popup menus, then tracked chrome, then windows. |
| Click: full window with drop shadow, transparent PNG, even when covered | done | win_window; shadow from shadow.js. |
| Option+click (or `disable-shadow`): no shadow, rounded corners kept transparent | done | |
| Space back to crosshair, Esc cancels | done | |
| ⌃ variant keeps transparency on the clipboard | done | PNG on the clipboard. |

## 1.4 ⌘⇧5: toolbar and recording

| Item | Status | Note |
|---|---|---|
| ⌘⇧5 opens the bar at the bottom centre of the pointer's display; again closes | done | wire_capture W1. Also cancels a countdown and stops a recording. |
| Capture Entire Screen (click a display) | done | wire_capture W2b. |
| Capture Selected Window | partial | Works; the bar hides while the picker is up (macOS keeps it visible). |
| Capture Selected Portion: editable rect, 8 handles, move, size label, remembers last selection | done | tb_basic, tb_more, wire_capture W2a. |
| Record Entire Screen / Record Selected Portion | done | wire_record (private PipeWire): vp8 .webm of the right size and length. |
| Capture/Record button and Enter; ✕ and Esc close | done | |
| Bar draggable, position remembered | done | `toolbar-position` setting (tb_more). |
| Options: Save to Desktop / Documents / Clipboard / Preview / Other Location… | done | tb_folder, wire_capture W3. Preview = Markup on a temp file (see gaps). |
| Options: Timer None / 5 / 10 with countdown | done | Countdown over the capture area. Esc, a click on it, or ⌘⇧5 cancels (wire_esc, wire_capture W4b). |
| Options: Microphone | partial | Choices from `pactl`; the harness has no audio source, so only unit-tested. |
| Toggles: Floating Thumbnail, Remember Last Selection, Mouse Pointer, Mouse Clicks | done | wire_cursor checks the pointer pixel-exactly; rec_main covers the click rings. |
| Save location and toggles also apply to ⌘⇧3 / ⌘⇧4 | done | createCaptureView wraps the capturer (wire_capture W4–W7). |
| Stop button in the top bar; ⌘⌃Esc stops | done | Panel indicator; Ctrl+Alt+Esc is bound only while recording. |
| Thumbnail of the video after stopping | done | app_video, wire_record R4 (play badge and duration). |
| Output `Screen Recording … at ….webm` | done | No `.undefined` names left (recorder renameToExt). |
| Settings persist across logouts | done | All in GSettings. |

## 1.5 Floating thumbnail

| Item | Status | Note |
|---|---|---|
| Slides in bottom-right of the capture's display, about 5 s | done | 16 px from the edges (thumbnailPlacer SHADOW_MARGIN 14 = app geometry). |
| File written only when the thumbnail goes away | done | thumb_core. |
| Hover keeps it; swipe right saves at once | done | thumb_core. |
| Click opens Markup (video: default player) | done | thumb_markup, app_video. Markup title shows the final file name. |
| Drag out into an app; a drop counts as handled | done | thumb_dnd, app_video (GTK drop target). Chrome/Slack/Files not tried on the real desktop. |
| Right-click menu (Save to Desktop/Documents/Clipboard, Open in Markup, Show in Files, Delete, Close) | done | thumb_menu; videos get a matching menu without Markup. |
| New capture commits the previous one, not in the image | done | |
| Quick captures stack upward | done | thumb_stack, 16 px gap. |
| Thumbnail off → files written at once | done | |

## 1.6 Markup editor

| Item | Status | Note |
|---|---|---|
| Opens from the thumbnail and from Save to: Preview | done | thumb_markup, app_markup (OpenMarkup over D-Bus). |
| Sketch with shape recognition and "Use Original Drawing" | done | mk_sketch. |
| Draw (pressure with a pen) | partial | Mouse drawing verified; stylus pressure unit-tested only. |
| Shapes: line, arrow, rect, rounded rect, oval, bubble, star, polygon, Highlight, Loupe | done | mk_shapes. Layout differs: line/arrow/rect/oval are toolbar buttons, the rest under "More Shapes" instead of one Shapes menu. |
| Text: font, size, colour, B/I/U, alignment, double-click edit | partial | Works through cairo's basic font API (python3-gi-cairo is not installed, so no Pango: no glyph fallback or complex scripts). |
| Shape style: width, dashes, arrowheads, shadow | partial | Shadow is offset copies, not a real blur. |
| Border / fill colour with palette and custom picker | done | mk_edit. |
| Rotate left / right | done | markup_more, app_markup. |
| Shapes editable until Done; handles; green midpoint curve handle | done | markup_edit. |
| Delete/Backspace, Shift constrain, ⌥-drag duplicate, arrow nudge | done | mk_edit. |
| Done flattens and saves over the original (or clipboard) | done | |
| Revert, unlimited Undo/Redo | done | |
| Delete moves to Trash (asks before deleting permanently where Trash isn't available) | done | |
| Share: Copy, Show in Files, Open With… | done | mk_share. |
| Closing without Done asks to keep the edits | done | Keep Edits / Discard / Cancel. |
| Full-resolution output | done | |

## 1.7 Crop

| Item | Status | Note |
|---|---|---|
| Crop frame with 8 handles, move by dragging inside, Shift keeps aspect | done | markup_crop. |
| Outside dimmed, size in pixels shown | done | |
| Enter / Crop again applies, Esc cancels only the crop | done | |
| Non-destructive until Done; Undo/Revert restore; annotations survive | done | |
| Clamped to the image, at least 1×1; snaps to borders | done | CropSession clamp and 8 px snap. |
| Crop in the rotated frame; Done writes only the cropped pixels | done | |

## 1.8 Output and settings

| Item | Status | Note |
|---|---|---|
| `Screenshot YYYY-MM-DD at HH.MM.SS.png`, `(n)` on collisions, configurable prefix and date | done | naming.js, core_screens S2. |
| Settings keys: location, disable-shadow, name, include-date, show-thumbnail, remember-selection, show-cursor, timer, sound, keybindings | done | GSettings schema; prefs window (wire_prefs). |
| `type`: png, jpg, tiff, pdf | partial | png and jpg only; tiff and pdf missing. Save to Preview always writes PNG. |
| Shutter at capture time, system sound player | done | |

## Known gaps

- Capture Selected Window from the toolbar hides the bar while you pick.
- Markup has no single macOS-style Shapes menu (common shapes are toolbar buttons, the rest in
  More Shapes), because the markup_* tests click the toolbar buttons directly.
- Save to: Preview keeps the edited image in `$XDG_RUNTIME_DIR/macshot/preview-*/` (RAM, lost at
  logout) unless you save it elsewhere with Share. This needs a product decision.
- Text uses cairo's basic fonts; install `python3-gi-cairo` to enable the Pango path (untested).
- Shape shadows are not blurred; stylus pressure is unit-tested only.
- No tiff/pdf output; the Save to list shows folders by basename only, so a custom folder named
  like Desktop looks like a duplicate.
- GNOME's screencast service adds a `<name>.undefined` entry to Recent files when a recording
  stops (the service's doing).
- Under heavy load (4 headless shells at once) a recording start once timed out after 30 s; the
  next start worked.
- A microphone name that no longer exists records from the default input (PulseAudio's fallback
  for `pulsesrc device=`), not video only.
- Untested in the harness: HiDPI and mixed scaling, a real microphone, dragging into Chrome/Slack.

## Test results (2026-11-27)

`make check` OK; `make test` OK (77 gjs, 248 python). Every `tests/e2e/*.sh` run one at a time as
`fin-<script>`; real dconf unchanged. Scripts with no PASS lines are observational: their output
was read and matched the expected sizes, files and states.

| Script | Result | Script | Result |
|---|---|---|---|
| app_markup | PASS 10/10 (after fixing a stale click) | rec_stress | OK (observational) |
| app_video | PASS 27/27 | reg_thumbplace | PASS 6/6 |
| basic | OK (observational) | smoke | OK |
| core_screens | OK (observational) | tb_basic | OK, T4 pixel match |
| core_select | PASS 11/11 pixel matches | tb_folder | OK (observational) |
| core_thumb | OK (observational) | tb_more | OK (observational) |
| markup_crop | PASS 12 | tb_rec | OK (no PipeWire by design: error path) |
| markup_edit | PASS 26 | tb_rv_integ | OK (observational) |
| markup_more | PASS 18 | tb_wiring | OK, X1 pixel match |
| markup_open | OK (no assertions) | thumb_core | PASS 17 |
| mk_edit | PASS 16 | thumb_dnd | PASS 6 |
| mk_look | PASS 8 | thumb_markup | PASS 9 |
| mk_shapes | PASS 22 | thumb_menu | PASS 12 |
| mk_share | PASS 5 | thumb_stack | PASS 3 |
| mk_sketch | PASS 15 | win_thumbs | OK (observational) |
| rec_main | OK (all 7 steps, private PipeWire) | win_window | OK (observational) |
| rec_probe | OK | wire_capture | PASS 29 |
| wire_cursor | PASS | wire_esc (new) | PASS 12/12 |
| wire_prefs | OK | wire_record | PASS 22 |

## Trying it

See the README: `make install`, log out and back in, `gnome-extensions enable macshot@fineanmol`;
or `make try` for a nested shell without logging out. Logs:
`journalctl --user -f -o cat /usr/bin/gnome-shell | grep macshot`.
