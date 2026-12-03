# Playset groups

Named groups in the playset list (sidebar), for people with many playsets ("Alternate start dates", "Magic", "Total conversions"...). **Manager only**: groups are never written to a game file, the Paradox launcher's database, `dlc_load.json` / `content_load.json`, EU5's `playsets.json`, desktop shortcuts, or an exported playset (the playset share format has no group field, and `playsets.json` is not touched either).

## What the user sees
- **+ Group** (next to the *Playsets* heading) or *New group…* in a playset's right-click menu opens a window: a name, an icon from a grid of 28 generic drawings (folder, star, calendar, clock, globe, wand, flask, sword, shield, crown, castle, book, gear, tank, plane, ship, flag, leaf, flame, skull, heart, bolt, bookmark, puzzle, magnifier, home, coin, anchor; small inline SVG drawings in the page, taking the colour of the text or of the group) and an optional colour. A group with no icon of its own shows one chosen from its name (calendar for "Alternate start dates", wand for "Magic", globe for "Total conversions", gear for "Tech mods", flag for "Flavor", flask for "Testing mods", home for "General (1836 setups)", folder for "Unsorted" and anything else); that is only shown, never written to the file. **Edit group…** in a heading's right-click menu opens the same window.
- **Starred** is a view at the very top, not a group: it lists every starred playset (the star button on each row, or *Star this playset* in the right-click menu). The playset still lives in its own group too. It is hidden when nothing is starred, cannot be renamed, deleted or dropped onto, and its collapsed state is remembered by the page. Within a group the order is the group's own order (stars no longer reorder it).
- A heading per group, with its icon and the number of playsets. **Click** it to collapse or expand (remembered). A collapsed group that holds the open playset shows its name next to the heading.
- **Right-click a heading**: Edit group (name, icon, colour), Move up, Move down, New group, Delete group.
- **Right-click a playset** -> *Move to group* (a tick marks its group) or *New group…*.
- **Drag a playset** (press on its row and move): a copy of the row follows the pointer, the original is dimmed, and a dashed copy of the row marks the slot it will land in while the other rows make room. Onto a row: before it when the pointer is in its upper half, after it in the lower half (this also reorders inside a group). Onto a heading: last in that group; a collapsed group opens after about a second of hovering; an empty group shows the slot too. A drop that would do nothing (Starred, outside the list) shows the not-allowed pointer and changes nothing. **Esc** cancels. The list scrolls when the pointer is near its top or bottom edge. Dragging is off while the Find box has text (the visible order is then not the real one).
- **Unsorted** is a real group: always there, last, can be renamed but not deleted. Every playset that is in no group lands in it: made with *+ New*, imported, duplicated, from a preset, brought in from the launcher, or released by a deleted group. Deleting a group never deletes a playset.
- A playset is in exactly one group, in the group's own order (drag to change it).
- A **Find a playset** box shows above the list when there are more than six playsets; groups with no match are hidden and collapsed groups open while searching.
- The built-in *No mods* playset stays above the groups and cannot be grouped.

## The file
`playset-groups.json` in the game's data folder (`%APPDATA%\Ronin Mod Manager\<game>\`), one per game:

```json
{"version": 1, "groups": [
  {"id": "g1", "name": "Alternate start dates", "collapsed": false, "icon": "calendar", "color": "teal", "playsets": ["28aed82f", "4f2420f7"]},
  {"id": "g8", "name": "Unsorted", "collapsed": false, "playsets": [], "default": true}
]}
```
- Group order and the order inside `playsets` are the display order. `playsets` holds the keys of `playsets.json`.
- `icon` (a name from the icon set) and `color` (`#rrggbb` or a palette key: red, orange, gold, green, teal, blue, purple, pink, grey) are optional and only written when the user picked them; files from before icons keep working and are not rewritten to add them. An invalid value is ignored.
- `default: true` marks the Unsorted group (written by the app). A file without the flag works: the group called "Unsorted" becomes the default; with none, an empty one is created.
- A playset listed twice (also in two groups) stays in the first. A playset id that no longer exists is ignored and dropped on the next save (not when the app has no playsets at all at that moment, so a hiccup never empties the groups).
- Missing file: no groups. Damaged or wrong file: copied to `playset-groups.bad-<time>.json` beside it and the app starts with the default group only; the next change replaces the file. A rolling `.bak` is kept like the other files. Writes are atomic.
- The app backup (Settings -> App) includes the file; Undo/Redo does not cover groups (it covers playset contents). A playset restored from *Recently deleted* comes back into Unsorted.

## The sidebar
The playset column is wider than before (280 pixels) and its right edge can be dragged (double-click: the usual width again). The width is kept in the app's own settings (`sidebar_width` in `settings.json`; 0 = the usual width).

## Code
`modmanager/groups.py` (file, rules), `GameApp.group_action` and the `playset-groups/<action>` routes in `server.py` (docs/12-api.md), `renderPlaysets` and the menus in `static/app.js`. Tests: `tests/test_groups.py`.
