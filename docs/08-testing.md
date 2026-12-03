# Testing

Everything below runs without a game, Steam or network. **Nothing here proves the game accepts what we write**; that needs a real install (docs/13).

## Run
```bash
python -m unittest discover -s tests -t .                       # ~500 tests, ~15 s; Python 3.8-3.13 (CI)
npm i --no-save playwright && npx playwright install chromium
node tests/e2e/ui.mjs                                            # browser end-to-end; one script per area in tests/e2e (ls it)
GAME=ck3 node tests/e2e/ui.mjs                                   # the same flow on CK3 (default VIC3)
```
`tests/__init__.py` points `MODMANAGER_CONFIG_DIR` at a throwaway folder, and each server test uses its own, so no test touches your real config or Steam.

## Unit and API tests (`tests/`)
| File | Covers |
|---|---|
| `test_games.py` | the game registry's pinned facts (app ids, load files/styles, markers), themes complete, nothing marked verified |
| `test_detect.py` | installs in any library for **each game**, other games not mistaken, pasted deep paths, renamed folders, `libraryfolders.vdf`, versions, user dirs, config dir, logos (per game, size/type limits, Steam cache by app id, fetch validation) |
| `test_scan_games.py` | metadata in all three locations and both relationship spellings, ids beating renamed names, damaged/odd metadata, descriptors, conflicts in CK3-style and EU5-style layouts, categories, REPLACE/INJECT, replace_path, localization, symlinks, **base-game comparison** (flags, 3-way clash is not "vanilla", lazy parsing) |
| `test_store_games.py` | per-game load files (descriptor vs path style, Workshop stubs, backup, damaged file), store validation, rolling backup, damaged file never overwritten, share round-trip, workshop-id-over-name, cross-game refusal, **legacy share formats**, hostile documents, **migration from the standalone managers**, global settings |
| `test_presets.py` | preset validation (hostile fields, ids that could escape the folder), user/built-in loading, apply with missing mods, save-as-preset, the draft RICE preset is labelled unverified; `workshop.py` with a fake `steamcmd` runner (exact argv, no shell, failures per item, timeouts, "Success" text without the folder not trusted, one job at a time); the HTTP endpoints |
| `test_multigame.py` | one server, all games: state, load order, launch writes the right file and asks Steam for the right app id, games are isolated, share/import across games, unknown games/routes, bulk actions, static files/headers, Host/Origin checks, setup flow (pasted path, wrong game's install, first-boot detection, Workshop folder follows the library, base-game toggle), logo route |
| `test_launch.py` | **stub game** for every game: a fake executable records its argv, cwd and the load file it sees |
| `test_winners.py`, `test_crash.py` | choosing a winner (reorder, remembered, dependency refused, cancelled by a hand reorder) and crash help (log matching, signatures, Bannerlord paths, HTML reports, route) |
| `test_rnw.py` (+ `tests/rnwstub.py`) | Random New World: world-code decoding checked against the documented format (compact and JSON changes, typos, bombs, 64-bit seeds), reading a world's files, merging the sources, finding the generator, argument checks, commands that end on time even when a child program holds the pipe, no commands on Windows without `rnw.cmd`, importing a map folder, a world code or a `.rnworld` file (read, refused when damaged or wrong, dropped on the window), a real world code checked against its own record, the map's data and picture served from the app's own copy (a small generated atlas), the folder window (a fake program: chosen, cancelled and unavailable are told apart, nothing from the page reaches the script text), the files-only listing (no program started), and the routes against a stand-in generator (make, fail, cancel, add, remove, use one world, other games refused) |
| `test_githubmods.py` | GitHub mods (docs/27): strict address parsing, lookup with fake API answers, a temporary local git repository as the remote (add, check, update, undo, hand-changed files, scripts refused, failures leave nothing, https-only, hand-edited records), the archive path with a fake download, download host/redirect/size rules, dependencies between two copies of one mod, and the routes including the playset swap |
| `test_navstate.py` | Back / Forward (docs/04): the rules for what a history entry may hold and when a move is a new entry or only an update (`navClean`, `navPlan` in `app.js`, run in Node and skipped without it): unknown games, playsets, mods and tabs fall back to the area, junk and over-long or control-character strings are dropped, another game keeps no playset or mod id; and that the page wires the History API and that Crash help (beta) has no tab icon. The real Back button, the tab icons and the sidebar scrollbar need a browser and were tried by hand |
| `test_warntips.py` | The text of the warning tooltips (docs/04) (`issueTip` in `app.js`, run in Node and skipped without it): severity, message, mod and fix lines with the same fix wording as the Warnings tab, the cap of 8 with *...and N more*, the heading, very long messages cut, nothing for no warnings; and that the badges, tab and status bar carry the tooltip. The popup itself (hover, focus, position, Esc) needs a browser and was tried by hand |
| `test_groups.py` | playset groups (docs/28): the documented file format, order, a playset in two groups, unknown ids, damaged files kept aside, names (empty, duplicate, long, not text), the default group (renamed, never deleted, last), delete moves playsets to it, `index`, collapse remembered, never written once retired, the routes (make, rename, move, reorder, collapse, delete, restart, refusals, a deleted or duplicated playset), nothing about groups in game files, playsets.json or a shared playset, per game, and the backup round trip |
| `test_smartsort.py` | conflict-aware sort: size, patch wording, replace_path, dependencies win, no loops, ties reported |
| `test_save_import.py` | importing saves into a playset (copy only: all or chosen files, keep / keep both / replace with the old one moved to a backup, links never followed, overlapping folders and paths leaving the source refused); Victoria 3 always playing with the playset's own folder, the game's own saves kept beside it as an import source, the `ask_saves` setting |
| `test_core.py`, `test_order.py`, `test_order_property.py`, `test_compare.py`, `test_library.py`, `test_install.py`, `test_saves.py`, `test_update.py`, `test_fuzz.py`, `test_server.py` | carried over from the VIC3 manager and adapted: parsers, order engine (seeded random graphs: permutation, dependencies satisfied, idempotent, valid order untouched, cycles, 3000-deep chain), LIS-based compare, library tracking, safe install (zip-slip, bombs, symlinks, executables), save links (backup-first), update checker (fake GitHub, off by default, no request unless enabled), fuzzing of every parser and 400 mutated zips, HTTP hardening (413, bad Host/Origin, parallel clients) |

## Browser end-to-end (`tests/e2e/`, Playwright + Chromium)
- `ui.mjs` add a mod, hit the dependency problem, one-click fix, "why is it here", conflict, install a zip, reject a hostile launch argument, press Play against the stub, headers/Host handling. Runs for VIC3 and CK3.
- `rnw.mjs` the Random New World tab (EU5): next to Crash help, opens on a menu that lists the maps, Import my maps (lists a world with its settings, copies a folder in, remembers a code), Make a new map (finds a generator folder, makes a world through the stand-in generator, uses it (others and the hub off, loads last), removes it. Show map paints a small imported map, checks pixel colours per layer and the hover text.
- `undo.mjs` Undo/Redo with the buttons and Ctrl+Z/Ctrl+Y, a note on a mod (written, marked in the list, undone), the daily mod update notice, and restoring a deleted playset from Import.
- `textimport.mjs` Import → From a list (a pasted list with bullets, `[off]` and a mod that is not installed) and the text that Export as text writes.
- `order.mjs` drag and drop with auto-sort on and off, arrows, Sort now, enable/disable, fix, remove/re-add, drawer, persistence, independent playsets.
- `compare.mjs` Compare tab actions, Settings dialog (update check off by default), hostile update payload rendered inert, banner dismissal per version.
- `games.mjs` **all three games through the UI only**: setup dialog finds each install from a deep pasted path, Workshop folder derived, library/conflicts/order per game's folders, Play writes each game's own load file, per-game accent colours, last game remembered, RICE preset (unverified label, create playset, not-installed list, Open in Steam, no steamcmd button when unconfigured).

## What the tests found while porting (all fixed)
- Zip install still posted to the old un-prefixed URL after routing became per-game (found by `ui.mjs`).
- A conflict involving the base game *and two mods* was labelled "base game" and hid the real mod-vs-mod clash (found by the first browser screenshot, then pinned by `BaseGameComparison`).
- `python -m modmanager` worked but the PyInstaller entry would not: relative imports in `__main__.py` (found while writing CI; absolute imports now).
- Tests that read a non-hermetic config folder (fixed with `MODMANAGER_CONFIG_DIR`).

## Not tested by the suite (needs a real install or a real machine)
Real game start (checked by hand: CK3 and EU5 confirmed, see docs/22), Play for Victoria 3 and Bannerlord, real `steamcmd`, a Steam client handling `steam://url/CommunityFilePage/<id>`.

**Running the suite on a PC with the games installed:** the tests replace `webbrowser.open` so they cannot open `steam://` links. Twelve tests in `test_detect.py` and `test_multigame.py` expect "no game found" and fail when they find your real Steam install; they are meant for a machine without the games, like CI. `MODMANAGER_FOLLOW_UP=0` (set by `tests/__init__.py`) stops the game log's 15/90 s look-again timers.
