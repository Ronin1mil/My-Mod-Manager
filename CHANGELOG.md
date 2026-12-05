# Changelog

## 1.3.0 - Workers & Resources: Soviet Republic, playset groups and mods from GitHub
Workers & Resources: Soviet Republic joins the game list with real per-playset Workshop switching, playsets can be grouped, and mods can come straight from GitHub. Victoria 3 playsets each keep their own saves.

- **Workers & Resources: Soviet Republic.** A new game in the list. The game itself loads every subscribed Workshop item, so a playset switches Workshop items off with `DISABLESUBSCRIBED 1` in `media_soviet\config.ini` and links the ones it wants into `media_soviet\workshop_wip` (nothing is copied; your own folders there are never touched). A playset with every mod on puts the game back to normal. Play starts the game directly (`SOVIET64.exe`, DirectX 11.1), without the game's setup menu. **Graphics…** next to Play has that menu's choices: DirectX 11.1 or 11.0, monitor, resolution, windowed, V-Sync, language, and the quality lists. Saving changes only those lines in `media_soviet\config.ini`. Not yet tried in the game itself. Quick guide: docs/31-workers-and-resources.md.
- **Up to date only.** A Library button shows only the mods updated since the newest game version (dates from Steam's news for the game), or in the last 12 months. Rows and cards show each Workshop mod's update date. An older mod is not necessarily broken.
- **Adding a mod that needs other mods asks first.** It lists what it needs, adds those before it in the load order when you say so, and names the ones that are not installed with an Open in Steam button.
- **You don't own this game.** A game that is not found on any Steam library, and has no folder set for it, shows a page with its Steam store link, Look again, and It is installed somewhere else, instead of an empty setup.
- **Speed256x for Workers & Resources (optional, off by default).** Settings → Playing: the game's fast-forward runs at up to 300x and pauses itself on the events you tick (new month, research, construction, fire...). After Play the app loads `Speed256x.dll` from its own folder into the game: no third-party loader, nothing written to the game folder. You install the DLL from a folder you choose (never a Workshop folder; its SHA-256 is shown). Antivirus may flag the loading step. Not yet tried in the game itself.
- Fixed: the browser tests opened Steam links (Workshop pages) on Windows; links now open nothing while tests run.
- **Outdated badge.** A mod made for another game version shows a dashed amber **outdated · 1.13.\*** badge (the version it was made for) on its row in the load order and the Library, and in its details. It compares the major.minor version only, so a mod one patch behind (1.15.1 on 1.15.2) is not called outdated, and `1.15*` counts as `1.15.*`. Mods that state no version get no badge. Tests: tests/test_outdated_badge.py.
- **Random New World: Cancel right after Start now stops the generator.** Cancel pressed while the program was still starting found no process to end, so the job was marked cancelled but the program ran to the end anyway. The job now ends the program as soon as it starts.
- **Tests no longer see the real Steam.** On a PC with Steam installed, 13 detection and logo tests found the real games and the real logo cache (through the Windows registry and the `<drive>:/SteamLibrary` guesses), and failed. The test setup now blocks those lookups as it already did for steamcmd and the non-Steam games list.
- **Play no longer starts a playset with no saves without asking.** A playset with its own save folder that is still empty, while saves exist in another playset or in the game's own folder, now opens the same "Saves for ..." window Victoria 3 has (play with its own saves, or copy saves in first; "Don't ask again" is per playset). Starting from a shortcut, which cannot ask, writes a SAVES line to the game log. Saves are never moved or deleted by this. CK3 saves in the newer binary format (autosave_exit) are now read for their game version, so the "saves were made on another version" warning no longer fires from an out-of-date launch record.
- **Faster scanning on bigger PCs.** The start-up check now uses every core but one (up to 16 worker processes, fewer when the PC is short of free memory; it used to stop at 6), and the file reading uses twice as many threads as the PC has cores (12 to 48; it used to be a fixed 12). A small PC behaves as before.
- **Victoria 3: choose where a playset's saves come from.** Every Victoria 3 playset now always keeps a save folder of its own, and Play only switches which folder the game's `save games` link points at. Pressing **Play** opens a short menu: **play with its own saves** (the default), or **bring saves in from somewhere else first** — another playset's saves, the game's existing saves (the ones that were in `save games` before), or any folder you choose. You tick which saves to copy; the originals are never moved. If a save with the same name is already there you choose to keep yours, keep both, or replace it (the replaced one goes to a backup folder, never deleted). A **Don't ask again for this playset** box turns the menu off; Playset settings turns it back on and has an **Import saves now…** button. A Victoria 3 playset that used the game's existing saves before now gets its own (empty) folder on its next Play; the old saves are still there as "The game's existing saves" to import. Other games are unchanged. A playset's desktop shortcut starts the game without the menu. How it works: docs/02-game-notes.md (Saves and versions).
- **Warnings show their text on hover.** Hover over (or Tab to) the error / warning badge on a mod, the Warnings tab or the error count at the bottom to see the whole warning: error or warning, what is wrong, which mod, and the suggested fix. A mod with many warnings lists up to 8, then how many more there are. A warning you hid in Warning settings no longer leaves its badge on the mod row.
- **Back and Forward.** The window's Back button, Alt+Left / Alt+Right and a mouse's back and forward buttons return to the last place you were: the game, playset, tab (Library, Load order, Warnings...) and the mod whose details were open. Back never leaves the app and never reloads it, and a playset or mod that no longer exists is skipped instead of breaking the page.
- **Icons on the tabs.** Library, Load order, Warnings, Conflicts, Files, Compare and Presets each have a small drawn icon (Crash help (beta) has none); in a narrow window only the open tab shows its name.
- **The playset list no longer changes width.** Switching from *No mods* to a playset with many mods made a scrollbar appear that squeezed the names. Now only the list scrolls, with a reserved thin gutter; long names end in an ellipsis and show in full as a tooltip.
- **Groups for playsets.** Keep playsets together under names such as "Alternate start dates": **+ Group** above the list opens a window for a name, an icon (28 small generic drawings) and a colour; right-click a group's heading to edit it, move it up or down, or delete it, and right-click a playset to move it into a group, or drag it: a copy of the row follows the pointer, a dashed copy shows where it will land while the other rows make room, Esc cancels, a collapsed group opens while you hover over it, and the list scrolls near its edges (this also reorders playsets inside a group). **Starred** at the top lists every playset you starred (a view: they stay in their groups). The playset column is wider and its edge can be dragged. Click a heading to collapse or expand it; a collapsed group still shows which playset is open. A group called **Unsorted** is always there (last; it can be renamed, not deleted) and takes every playset that is in no group: new, imported, copied, from the launcher, or from a group you delete. Deleting a group never deletes a playset. Groups live only in this app's own file (`playset-groups.json` in the game's data folder, also in the app backup); they are never written to the game, the launcher, shortcuts or exported playsets. Each game has its own. A box above the list finds a playset by name once there are more than six. How it works: docs/28-playset-groups.md.
- **Mods from GitHub.** *Add from GitHub…* takes the address of a public repository (and optionally a branch) and downloads it into the game's mod folder as a local mod, for games that have a mod folder. The Library shows a **GitHub** badge with the branch, the short commit id and the date; **Check mod updates** also compares each one with the newest commit on its branch; **Update** fetches the change (with git when it is installed: only what changed; otherwise the branch as one archive) and keeps the previous version for one **Undo**. When a Steam copy and a GitHub copy of a mod have the same id, the app offers **Use the GitHub copy in this playset**: it swaps the entry in that playset at the same position (one Undo step) and never touches the Steam subscription or the Workshop folder, and it is never done by itself. Both copies in one playset give a warning with a *Switch off* button, and mods that depend on the mod find the copy that is in the playset. A new version comes with three choices: **Update now**, **Skip this version** (not offered again until a newer one appears; *Stop skipping* undoes it) and **Open on GitHub** (the release page, or the newest commit's page, built from the checked repository name). The newest commit's date and first line are shown, and a release or tag when there is one. Only public repositories; nothing with programs or scripts is installed; files you changed by hand are not overwritten without asking. How it works and what it checks: docs/27-github-mods.md.
- **No more "(launcher)" copies of any kind.** When the launcher has two playsets with one name, the second is imported as "<name> (2)" instead of "<name> (launcher)", so the app never makes a playset whose name ends in "(launcher)" (together with the fix above that stops launcher playsets from coming back as copies).
## 1.2.0 - Four more games, Undo, backups and playset shortcuts
Europa Universalis IV, Hearts of Iron IV, Stellaris and Imperator: Rome are in the game list, every change to a playset can be undone, and all your playsets fit in one backup file.

- **Four more games: Europa Universalis IV, Hearts of Iron IV, Stellaris and Imperator: Rome.** They work like Crusader Kings III: playsets, conflicts, Play writes `dlc_load.json` and starts the game directly when its launcher says which program to start. Where each game keeps its files was taken from the code of [Irony Mod Manager](https://github.com/bcssov/IronyModManager), which supports these games, not guessed. They have not been tried on a real PC yet, so tell us what you find (Settings → Game → **Check this game** shows what was found). The "Stellaris" and "Imperator: Rome" templates in *Add a game* are gone because the games are built in now; a Crusader Kings II template took their place.
- **No more "(launcher)" copies.** The app writes its playsets into the game's launcher by name; Import then found them there and made a second playset called "<name> (launcher)" every time. A launcher playset whose name is already a playset here is now recognised as the launcher's copy and left alone, also by the automatic import.
- **New playset asks about saves.** *+ New* now asks where the playset's saves go: **no saves** (a save folder of its own, empty at first), **a folder you choose** (Browse… opens the system's folder window; a folder that already holds saves brings them with it), or **your existing saves**. Playset settings has the same choice. Before, a new playset quietly got its own folder. Nothing is deleted either way: the game's save folder waits next to it and comes back when a playset that uses it plays. **Bannerlord** gets saves per playset too (its `Game Saves` folder; not yet tried on a real PC).
- **Import a playset from a mod list.** Import → *From a list* takes a pasted list, and *From a file* now also takes a `.txt` file: one Workshop link, Workshop id or mod name per line, `[off]` for a mod that stays switched off. Lists copied from forums usually work as they are. Playset settings → **Export as text** writes one. Hand-made JSON playset files are easier too: `format` may be left out and a mod may be just its link, id or name. How to write either by hand, or have another AI write one: docs/26-playset-files.md.
- **Undo and Redo.** The ↶ Undo and ↷ Redo buttons above the list (or Ctrl+Z and Ctrl+Y) step back and forward through every change to a playset: mods added or removed, order, switches, name, notes, settings. 30 steps per playset, kept when the app is closed. One action is one step, even when Auto-sort moved things right after it.
- **Deleted a playset by mistake?** *Import → Recently deleted* lists the last 10 and brings one back as it was.
- **Notes on mods.** In a mod's details panel, write why it is in this playset or why it is switched off. A ✎ next to the mod shows the note when you point at it, and the note goes along when you Export the playset.
- **Backup and restore** (Settings → App). *Save a backup* puts all your playsets (with their Undo steps), notes, settings, added games and your own presets, for every game, in one `.zip` file: for a new PC, or before trying something. *Restore from a backup* puts them back; what you had is saved first in the app's data folder (`app-backups`), so a restore can be undone too. Mods, saves and logos are not in the file. A backup is checked completely before anything is replaced.
- **A desktop shortcut for a playset** (Playset settings → *Desktop shortcut*, Windows). Double-click it to start the game with that playset straight away, without opening the app. Anywhere else the app shows the command that does the same (`--game <id> --play <playset>`).
- **Conflicts: filter by folder and copy as text.** Pick a folder (`common/traits`, `events`, ...) to see only its conflicts, and *Copy as text* puts the list (kind, file, mods in load order, which one wins) on the clipboard for a bug report to a mod author.
- **Tell me when Workshop mods were updated** (Settings → App, off by default). Once a day, when a game opens, the app asks Steam which Workshop mods have a newer version than the one on your PC and names the ones in your playset above the load order. *Check mod updates* in the Library still asks every time you press it.
- **Security:** the app's local server now refuses requests that another website makes (Edge and Chrome mark them). Before, a web page open in your browser could make the app do work, or on Windows look at a network path such as `\\host\share`, which makes Windows try to log in to that host.
- Fixed: a request still running when *Erase all data* or *Restore* finished could write the old playsets back over the new ones.
- Behind the scenes: the checks that run on every change now also look for unused or misspelled names in the code, and use the current versions of GitHub's build tools.
## 1.1.3 - Random New World: a menu first, import your own maps, honest about the Workshop copy
- **Playsets made in the app now reach Victoria 3 at once.** Only Crusader Kings III followed the app live; for Victoria 3 the launcher's playsets (`launcher-v2.sqlite`) were written only when you pressed Play and only for the playset you played, so a playset you made or copied in the app did not exist there yet. Now Victoria 3 follows the app like Crusader Kings III: after every change (make, copy, merge, import, activate, edit, delete, applying a preset) the load file and the launcher get the active playset (made the active one, as before) and every other playset of the app that the launcher does not have yet, under the same name with its mods (never made the active one). A launcher playset that has that name already is not changed. Crusader Kings III also syncs after copy, merge, make, import and preset now. The launcher must be closed; it learns mods it does not know the next time it starts.
- **Everything is done in this app; Random New World's own window is never opened.** The **Open generator** button is gone. Under Make map there is a **Settings (optional)** menu: Land, Peasant share and Historical turbulence for every world type, and Wall width, Wall position and Gaps in the wall for The Wall. A box left empty keeps the world type's own value. Random New World's command line takes only a world type and a seed, so the app writes your numbers into the world code and builds that code with `rnw.cmd`. Not offered yet: the per-resource frequencies and the other advanced settings, because their units are not known well enough to set safely (a code made in Random New World's window with them can still be pasted into "or a world code").
- **Buttons are easier to read.** Main buttons (Use this world, Show map, Make map, Import, the selected chip...) now have white bold text on a deepened version of the colour scheme, in every scheme (before, Midnight, Forest, Rose and the game colour schemes put near-black text on mid blue, green or pink). Other buttons have a stronger outline, **Play** is green, and buttons that remove things (including Remove from game) are red.
- **An open map can be closed.** The map opens above the list, so it is scrolled into view; its title bar stays at the top while you scroll and has **✕ Close the map**, there is another **Close the map** at the bottom, the map's button in the list turns into **Hide map**, and **Esc** closes it too.
- **A world you make (or add) is turned on in your playset by itself.** When the build finishes, the new world is switched on in the active playset (the other worlds and the generator itself are switched off, it loads last) and the app tells you which map you will now be playing on, and to start a new 1337 campaign. The warning "The generator itself is switched on in this playset" is gone, since that is handled for you. **Use this world** is still there for worlds you already had.
- **Fixed "Choose or paste the folder of Random New World first" after a folder was found.** The box showed the folder in use, but the Check this folder button only looked at what had been typed, so pressing it right after a check said nothing was chosen. It now checks the folder shown in the box, and Browse… opens at that folder.
- **It is now clear that rnw.cmd comes only with the GitHub version.** Making maps needs `rnw.cmd`, and only the GitHub version of Random New World includes it. The Make a new map screen shows a note with a link to the GitHub download until a folder with `rnw.cmd` is chosen, the menu card and every "rnw.cmd was not found" message say the same, and the note disappears when `rnw.cmd` is found.
- **Choosing the folder now searches it properly, and no website is named.** Check this folder (and Browse…) searches the chosen folder and every folder inside it (up to 8 levels, bounded in time) for `rnw.cmd` and the Random New World program; if `rnw.cmd` is not there it also searches the two folders above, so choosing a folder inside the package still finds it, and the folder that really holds it is remembered. The report says what was searched. The suggestion of a Steam Workshop folder and the Steam Workshop link are gone from the tab.
- **A map's settings open and close reliably.** The "Settings" line under each map is now a button (▸ / ▾) that opens its settings, keeps them open when the list is redrawn, and has a **Hide settings** button at the bottom to close them again. (The old expander closed by itself on a redraw, so a click seemed to do nothing.)
- **The menu lists all your maps.** The tab opens on the menu and reads the list of your maps at once (your mod folder and this app's own records, including imported .rnworld files; no program is started), so "Your maps" and Show map are there without choosing anything. (It said "Nothing has been loaded yet" while the maps were in the Import screen.)
- **The tab opens on a menu.** Choose **Import my maps** (reads your mod folder only; no program is started) or **Make a new map** (finds the generator, then builds). Every step is written in a "What I'm doing" box, so it is clear what the app is doing and what comes next.
- **Import my maps:** lists the maps in your mod folder with their settings; **copy a map folder in** from anywhere (one map, or a folder that holds several; it is copied in the background with progress, never moved, never overwrites, and a half-copied map is never left behind); **remember a world code** (shows its settings; Add to game rebuilds it); and an optional "ask Random New World for its own list". A .zip of a map can still be dropped on the window; a dropped folder gets an explanation, because a browser cannot give the app a folder's location.
- **Fixed the real cause of the endless loading.** The Steam Workshop copy holds only `Random New World Generator.exe`, not `rnw.cmd`. On Windows that program, given `--cli`, prints nothing and can stay open for ever (214 seconds in the log, until the app was closed). The app now only runs commands through `rnw.cmd` on Windows, says so when it is missing, and points to the standalone Windows package on GitHub, which includes it.
- **Browse… opens the system's folder window** (PowerShell's folder window on Windows, tkinter elsewhere) wherever the app asks for a folder: Random New World's folder, and the map folder to import. Choosing the generator's folder checks it at once. If no folder window can be opened, pasting the path still works.
- **No more searching for the generator.** Make a new map asks you to point to the folder where Random New World is installed, searches that folder, and tells you what it found (the command line, the window program, whether maps can be made from there). The whole disk is never searched. (A Steam Workshop suggestion was shown here in an earlier nightly build; it is gone, see below.)
- The log now also lists what is in the generator's folder, so where `rnw.cmd` lives (if anywhere) can be seen.
- **Settings > App has an "Open the GitHub page" button** that opens the project's page (downloads, changelog, problem reports) in your browser.
- **Make a new map always shows the folder box with Browse…** (it opens the file explorer), also when a folder is already remembered; before, a remembered folder hid the box behind "Use another folder…". The menu card says where it is.
- **Clicking the dark background no longer closes Settings** (and the other windows): they close only with their buttons or Esc, so changes are not lost by a stray click.
- **Browse… uses Windows' current folder window** (the Explorer-style one, with address bar, search and Quick access) instead of the old small tree of folders. The old one is only a fallback if the new one cannot be built on a PC.
- **Map files (.rnworld) can be imported.** A .rnworld file is what Random New World exports for one map. Choose it with **Choose a .rnworld file…**, paste its path, point to a folder that holds several, or drop it on the window: the app remembers the map (name, tag, world code, settings, the generator's own record) and lists it; nothing is built or copied. **Make this map** on such a map opens Make a new map with its world code filled in. Only the two small description files in the archive are read, with size limits and a checksum check.
- **Show map: an imported .rnworld map is drawn as a real map**, not as the file's picture (which is a table of location numbers and looks like noise). Layers: Countries, Terrain, Vegetation, Climate, Cultures, Religions; hover shows the place, its country, culture, religion and population. Beside it, the characteristics in the file: land, wasteland, sea and lake counts, states and tribes, population, the largest countries, terrain, vegetation, climate, and the most common cultures and religions. The app keeps its own copy of the file's map data (newest 60), so the map still shows when the original file moves.
- A map imported by an earlier nightly build (before the app kept map files) stays in the list but has no picture; the list now says so and tells you to import its .rnworld file again, which adds the map. "Show map" is only offered when the app's saved copy exists.
- A real world code from the generator now decodes in a test to exactly what its own record says (world type, seed, generator version and every changed setting), so the decoder is checked against the real program, not only against the documented format.
- A generator command that is out of time is now ended for good on Windows too: its output goes to temporary files instead of pipes, so a program left running by `rnw.cmd` can no longer keep the app waiting (the Windows test run showed 30 seconds instead of a few).

## 1.1.2 - Random New World: the tab no longer loads for ever
- Fixed: opening the Random New World tab could hang with nothing shown. The generator's `rnw.cmd worlds` command was started in a way that, on Windows, could not be stopped when it ran over time (the program that cmd.exe starts kept the output open). Commands now get no keyboard input, are stopped with their whole process tree when the time is up (25 seconds for the list), and the tab then shows the worlds found in your mod folder with a note saying what went wrong.
- The game log (`RoninModManager-eu5.log`) now writes when the worlds command starts and when it finishes (or fails), with its first output, so a hang or an unexpected output can be read from the log.

## 1.1.1 - Random New World: a finished build is in the list at once; a log to check it
- Fixed: the page could see a build as "done" a moment before the new world was found in the mod folder, so the world only appeared after a refresh. The job now counts as done only after the folder has been read.
- The app log now records what Random New World showed on this PC (where the generator was found, what its `worlds` command printed, how many worlds were read, and any world code that could not be decoded) once per change, and the generator's last lines when a build fails. This is what is needed to check the beta against a real install.
- Update notices: confirmed and covered by a test. A normal copy is told only about official releases ("Version X.Y.Z"); only a copy installed from the nightly channel also hears about newer nightly builds.

## 1.1.0 - Random New World for Europa Universalis V (beta)
- **New tab "Random New World (beta)"**, next to Crash help, shown only in Europa Universalis V. [Random New World](https://github.com/Sir-Starch/eu5-random-new-world) is a separate program that builds a new map for EU5; every world it makes is a mod. The tab finds the generator (Steam Workshop item 3829217331, your mod folder, or a folder you choose), opens its window with **Open generator**, and runs its command line (`rnw.cmd`) for you.
- **Your worlds, with names and settings.** Every installed world is listed (also the ones the generator keeps as a copy or only as a code): name, tag, world type, seed, generator version, game build, when it was made, and a **Settings** section with every setting changed from the defaults, written in words. The settings are read from the world's own files, from its world code (decoded here), from the generator's library, and from this app's own record.
- **Make a world from the app:** choose a world type and a seed (or paste a world code), press **Make world**; progress, the generator's own messages and **Cancel** are shown. Everything about the world (code, type, seed, changed settings, game version, time taken, the generator's summary) is written to `rnw-worlds.json` in the game's data folder, so the specs of worlds made here are never lost.
- **Use this world:** adds the world to the current playset, turns every other world and the generator itself off (Random New World allows only one world at a time), and puts it last, after other mods. The page reminds you to start a **new 1337 campaign** and restart the game when switching worlds. Also **Add to game**, **Remove from game** (with a question first) and **Copy code**.
- Beta: nothing in this tab has been checked on a real PC yet (the generator's program name, the exact list it prints). If something is missing, the page says what it could not read. See docs/25-random-new-world.md.

## 1.0.9 - Releases are always "Version X.Y.Z"
- A copy that was installed from the nightly channel is now offered the newest official release whenever that release has a higher version number than the copy, and the banner and Tools > Check for updates call it **Version X.Y.Z**. Before, such a copy only ever heard about newer nightly builds, and called an official release by the wrong name.
- The old name for the in-between versions is gone from the whole app, the release page title, the docs and the changelog. The in-between versions are plain **nightly builds**, named by their build id (for example "nightly build 380cdcf"); official versions are **Version 1.0.7** and so on. The release tag on GitHub is still `test-build` because installed copies look for that tag; people do not see it in the app.

## 1.0.8 - Choose who wins a clash, and Crash help (beta)
- **Conflicts tab:** a new list at the top, **Mods that overwrite each other**: each pair with how many files and definitions clash, which one wins now, and a **Make X win** button. It moves the winner to load after the loser and remembers your choice; **Sort now** keeps it (ahead of every other rule). A choice that would break a dependency is refused with the reason. Reordering by hand the other way, or disabling a mod, cancels the choice.
- **Crash help (beta):** a new tab. **Diagnose last crash** reads the game's logs and newest crash folder, names known causes (out of memory, access violation, graphics driver, a missing assembly, a module built for another game version ...) and ranks the mods the logs name, together with the app's own findings (missing dependencies, wrong game version) and recently updated mods. Disable one suspect or all likely ones with a click. Clues, not proof: see docs/23-crash-help.md. Where each game writes its logs is not yet confirmed on a real PC, so the tab lists the files it read.

## 1.0.7 - Sort now also looks at overwrites
**Sort now** no longer only handles dependencies. After the dependency rules it reads which enabled mods overwrite each other (same file, same definition, or a folder one of them replaces) and orders those by rules of thumb:
- a mod that replaces a whole folder (`replace_path`) loads before the mods that add files to that folder, so it does not delete them
- a mod made for another one (its name contains the other's whole name) or called a patch / compatch / compatibility patch / submod loads after it
- of two clashing mods, the one with far more files (an overhaul) loads before the small tweak, so the tweak is not overwritten
- dependencies always win; a rule that would break one is skipped, so there is never a loop

A report shows what decided each move and lists pairs that overwrite each other with nothing to decide the winner (your order is kept for them). The button is always available now, also with Auto-sort on. Auto-sort itself stays dependency-only so editing stays instant. The game cannot say which mod should win a clash, so these are guesses, and the Conflicts tab is still the place to check.

## 1.0.6 - Drag and drop shows where the mod will land
- While you drag a mod in the Load order, a line shows the gap it will drop into and a chip names the new position ("Position 3 of 12")
- The list scrolls by itself when you hold the mod near the top or bottom edge
- The list reorders the moment you drop; the saved order follows (it is put back if saving fails)
- Late background updates no longer redraw the list in the middle of a drag

## 1.0.5 - Closable notices, fewer false alarms
- The "Workshop folders not shown" notice has an **x**; it stays hidden until the app is restarted
- A folder that is already read through a `mod/*.mod` file is no longer reported as missing
- A Workshop mod whose descriptor has its own name (for example `Pervasive_Crown_Authority.mod` in its folder) is now read: the only `.mod` file in a mod's folder counts as its descriptor

## 1.0.4 - Open a mod in the Workshop
Click a mod and the details panel has **Open in Workshop** (for any mod with a Steam Workshop id): it opens that mod's page in Steam, where you can read comments, rate or unsubscribe.

## 1.0.3 - Says why a Workshop mod is missing
A Workshop item whose folder exists but was not shown as a mod is now listed at the top of the Library with the reason: **empty** (Steam has not downloaded it; it may be removed or still downloading) or **no descriptor.mod or metadata.json** (with the files it does have). The same lines go in the game's log.

## 1.0.2 - Rescan blocks the window and shows a progress bar
While **Tools > Rescan** runs, nothing behind it can be clicked or tabbed to, and a card shows what it is doing with a progress bar that follows the real work (each game's mods read, each game's playsets checked). **Refresh** shows the same card. It closes by itself when the work is done.

## 1.0.1 - Bigger pictures, a start file and updates that cannot go backwards
- **Check for updates** is in the Tools menu: it asks, downloads the newest release, verifies its checksum, replaces itself and restarts. Your playsets and settings are kept
- **Pictures are about twice as big**, and they (and the rows) now grow with the text size. Settings > UI has a new **Picture size** (Small, Normal, Large, Huge)
- **Start file (Windows)**: Settings > App & updates > **Install on this PC** copies the app to a folder of its own (`%LOCALAPPDATA%\Ronin Mod Manager\app`) and writes `Ronin Mod Manager.bat` there. Start the app from that .bat. No admin rights needed, nothing else on the PC is touched
- **Install new versions when it starts** (turned on by the install above): the .bat's start asks GitHub for a newer release, checks it, installs it and then opens. Mods are never updated by this. Offline, it just opens
- A nightly build is no longer offered when it is from an older version than the one you have (nightly builds now say their version)

## 1.0.0 - Pictures, a loading screen and a calmer window
Every mod now shows its own picture, switching games has a proper loading screen, and the header keeps to the buttons you use all the time.

**How to install (Python edition only, no exe)**
- You need Windows 10 or 11, **Python 3.8 or newer** from python.org and Edge or Chrome. Nothing else
- Download **`Mod-Manager-python.pyzw`** below and double-click it, or run `py Mod-Manager-python.pyzw`. Your playsets and settings are kept
- Already on 0.9.x? Use **Check for updates** in the app: it updates itself

**What changed**

- **Mod pictures.** A mod's own `thumbnail.png` (or `.jpg`, `.webp`, `.gif`; also `preview.*`, `cover.*`, `icon.*`; in the mod folder, `.metadata` or `metadata`) is shown on the Library cards, next to every mod in the load order, and large at the top of the details panel. A mod without a picture gets a coloured tile with its initials, so nothing looks broken. Pictures are read from the mod's folder only (links are not followed, files over 3 MB are ignored); nothing is downloaded
- **Library as pictures.** The Library tab shows cards by default; **List** switches back to the old rows and the choice is remembered
- **An active-mods strip** on top of the Load order: the pictures of the first 16 enabled mods, rising in one after another each time you open a game
- **Loading screens.** Starting the app shows a loading screen (logo bars, progress line, what it is doing) instead of an empty window, and switching games covers the middle with the game's logo until its mods are read, instead of showing the previous game's list
- **A calmer header.** Refresh and Rescan moved into a **Tools** menu; Install mod, Auto-sort and Playset settings stay in view. Nothing was removed
- Focus outlines on every control, gentle hover and press feedback, and no animation at all when Windows is set to reduce motion
- Fixed: the colour scheme chosen under Settings > UI could show the game's own colours for a moment after switching games

## 0.9.14 - Crusader Kings III: changes reach the game at once
A mod you add in the app now shows up in Crusader Kings III even when you start the game from Steam.

**How to install (Python edition only, no exe)**
- You need Windows 10 or 11, **Python 3.8 or newer** from python.org and Edge or Chrome. Nothing else
- Download **`Mod-Manager-python.pyzw`** below and double-click it, or run `py Mod-Manager-python.pyzw`. Your playsets and settings are kept
- Already on 0.9.x? Use **Check for updates** in the app: it updates itself

**Confirmed on a real PC:** CK3 with the Divine Intervention Cheat Menu added in the app. Victoria 3, Europa Universalis V and Bannerlord still write their files at Play, as before.

**What changed**

- **Crusader Kings III: a change to the active playset now reaches the game at once, without pressing Play.** Starting CK3 from Steam opens the Paradox launcher, which writes its own active playset over `dlc_load.json` before the game starts, so a mod added only in this app (a cheat mod, for example) was missing in the game. After every change to the active playset (add, remove, reorder, switch on/off, sort, switch playset) the app writes `dlc_load.json` and also the launcher's own playset in `launcher-v2.sqlite`: the launcher playset with the same name gets the same mods in the same order and on/off state and becomes the active one (a new one is made when there is none of that name). Only while the Paradox launcher is closed (the status next to Play says so otherwise); the database is backed up once a day first (`launcher-v2.sqlite.ronin-backup-<date>`); a mod the launcher has never seen is listed as not known yet (the launcher finds it itself the next time it starts). Other games still write their files at Play

## 0.9.13 - Desktop icon and Add to Steam
Start Ronin Mod Manager from a desktop icon or from your Steam library.

**How to install (Python edition only, no exe)**
- You need Windows 10 or 11, **Python 3.8 or newer** from python.org and Edge or Chrome. Nothing else
- Download **`Mod-Manager-python.pyzw`** below and double-click it, or run `py Mod-Manager-python.pyzw`. Your playsets and settings are kept
- Already on 0.9.x? Use **Check for updates** in the app: it updates itself

**What changed**

- **Add to Steam** (Settings > App & updates, Windows): puts Ronin Mod Manager in your Steam library as a non-Steam game, with its icon, so it starts from Steam. Only while Steam is closed (Steam rewrites that list when it exits); your other non-Steam games are kept exactly, the old list is backed up next to it as `shortcuts.vdf.ronin-backup-<time>`, and pressing it again updates the entry instead of adding a second one. It goes to the Steam account that logs in automatically (or logged in last)
- **Desktop icon.** At the first start (Windows) the app asks once whether to put a Ronin Mod Manager icon on the desktop; Settings > App & updates can make it later. It starts this copy of the app: the installed exe, the `.pyzw` file with `pythonw`, or a source folder with `pythonw -m modmanager` (no console window), with the app's own icon. Windows writes the shortcut itself; nothing is asked again after either answer

## 0.9.12 - Saves per playset, faster start-up, Rescan, steamcmd for Bannerlord, Steam rate limits
Each playset now has its own saves, Play starts Crusader Kings III and Europa Universalis V with your playset's mods (both confirmed on a real PC), Victoria 3 gets the load file format it actually reads, and Bannerlord has eight ready-made presets that steamcmd can now download straight into the game. Start-up is about two and a half times faster, a new **Rescan** button redoes it while the app runs, playsets have a right-click menu, and Steam rate limits show a countdown instead of an error. (0.9.2 was never released; it went out only as nightly builds.)

**How to install (Python edition only, no exe)**
- You need Windows 10 or 11, **Python 3.8 or newer** from python.org and Edge or Chrome. Nothing else
- Download **`Mod-Manager-python.pyzw`** below and double-click it, or run `py Mod-Manager-python.pyzw`. Your playsets and settings are kept
- Already on 0.9.x? Use **Check for updates** in the app: it updates itself

**Not confirmed yet:** saves per playset, and Play for Victoria 3 and Bannerlord, have not been tried in the game since these fixes. If one does not start the way you expect, send `Documents\Ronin Mod Manager\RoninModManager-<game>.log`.

**What changed**

- **Every playset has its own saves.** A playset made from now on gets its own save folder, so the game's save list only shows that playset's saves (Prince of Darkness no longer lists your vanilla campaigns). One playset per game keeps the saves you already have: choose it in Playset settings with **Keep the game's saves with this playset only**, which also gives every other playset its own folder. Nothing is copied or deleted: while another playset plays, your existing `save games` folder waits next to it as `save games (shared)` and comes back when that playset (or *No mods*) starts. Not yet confirmed in a game
- **Fixed: going back to the game's saves never happened on Windows.** Once one playset with its own save folder had been played, every later playset used that folder too, and the first switch moved your saves to `save games (original backup)` and showed an empty folder afterwards
- **Victoria 3: Play now writes the load file the game reads.** The app wrote `content_load.json` like CK3's file (`"enabled_mods": ["mod/ugc_<id>.mod"]`), but Victoria 3 reads `"enabledMods": [{"path": "<mod folder>"}]` with full folder paths and uses no `.mod` files, so Play in the app did not change which mods the game loaded. It now writes the game's own format, keeps the other settings in the file and no longer creates `ugc_<id>.mod` files in Victoria 3's `mod` folder. Found by reading the files on a real install ([docs/22](docs/22-checked-on-a-real-pc.md))
- **CK3 and Victoria 3: Play starts the game itself, not the Paradox launcher.** Going through Steam opened the Paradox launcher, which writes its own playset over the app's load file when you press Play there. Play now starts the exe the launcher would start (`binaries/ck3.exe`, `binaries/victoria3.exe`, read from the game's `launcher/launcher-settings.json`) with the same `-gdpr-compliant` argument plus your playset's launch arguments. Steam must be running. A game executable you set yourself still wins; EU5 (no launcher folder) still starts through Steam. The game is started with `SteamAppId` set, the way Steam starts it: without it Victoria 3 asked Steam to start it again and quit, which opened the Paradox launcher anyway. Confirmed for CK3 (marked as verified); not yet confirmed for Victoria 3
- **Europa Universalis V is confirmed working** (marked as verified): Play makes your playset the game's active one and the game loads its mods in order. Its version, shown as "unknown" before (EU5 has no launcher folder), is now read from the game's own `logs/debug.log`
- **Bannerlord:** a new playset also starts with the official `BirthAndDeath` and `NavalDLC` modules when they are installed, in the order their dependencies need. The game log no longer says Play goes through Steam (it starts `Bannerlord.exe`)
- **Eight Bannerlord presets** from public Steam Workshop collections (Presets tab): 2026 Essentials, Immersive Vanilla, Mods That Every Bannerlord Player Should Have, Bannerlord 2026, Mods Of Bannerlord (War Sails), Realism Collection, Bannerlord v1.4.8 Modpack and BannerGourd, 12 to 50 mods each. Every id was checked on Steam; none was played, and most mods name 1.3/1.4 as their game version. A playset made from a Bannerlord preset now starts with the official modules (before, it had only the Workshop mods and the game could not start with it)
- The test suite can no longer open real links. On a PC with Steam, tests that pressed Play on a fake Victoria 3 sent the real `steam://run/529340`, so every test run opened the real Paradox launcher (which then wrote its own playset into the game's load file)
- Settings and the Presets tab link to Valve's SteamCMD page, for anyone who wants the optional steamcmd downloads
- Right-click a playset in the list for Open, Rename, Duplicate, Favourite, Settings and Delete (asks first; mods and its own saves are not touched). The built-in "No mods" playset has no menu
- **Refresh** (and the new **Rescan**) also look for steamcmd when Settings has none (or the file it named is gone): in PATH, `C:\steamcmd` and a `steamcmd` folder on each drive, Program Files, AppData, Downloads, Desktop and Documents. It fills in the path, and the account name when steamcmd has exactly one cached login. It only looks; steamcmd is never run by the search
- A steamcmd download without a saved login ("Cached credentials not found") now stops after the first item and says how to log in once (`steamcmd +login <account> +quit` in a terminal), instead of failing every item with steamcmd's last line
- **Open in Steam** goes through the missing mods one at a time: it opens the first mod's Steam page, then **Next mod** opens the one after it (with **Open it again** and **Stop**), instead of opening every page at once
- **Rescan** button next to Refresh: start-up's work again for every game you use, while the app keeps running. Folders in Settings that are gone are forgotten and found again (the game install on every Steam library of every drive), every mod is read again, steamcmd is looked for, and every playset's conflicts are worked out again in worker processes (about as long as starting the app). Refresh stays the quick re-read of the current game; the Presets tab's old "Rescan" button is now called Refresh too
- **Bannerlord: Download with steamcmd now works.** The game only loads modules from its `Modules` folder or Steam's own subscriptions, so steamcmd downloads (which land in steamcmd's folder) were never seen. Each downloaded item is now copied into `Modules` (an older copy goes to the backup folder first) and marked with its Workshop id, and every playset that listed the Workshop item uses that copy in the same place. Steam does not update these copies and the game prefers them over a subscribed copy, which keeps a working version when an update breaks a mod; both buttons now say which does what
- **Steam rate limits are shown, not just failed on.** steamcmd now logs in once per 10 mods instead of once per mod (dozens of logins in a row is what makes Steam answer "Rate Limit Exceeded"). When Steam limits it anyway, the download waits with a countdown in the download panel ("Trying again in 27:41", with **Retry now**) and then carries on with the mods that are left, up to three times; Steam does not say how long its login limit lasts, so the wait is an estimate (30 minutes, then longer). Collection imports and update checks get Steam's "too many requests" answer as a countdown bar instead of an error, use Steam's own wait when it gives one, and do not ask Steam again until it is over. A failed mod now shows steamcmd's own line about it, not the shutdown noise after it
- Custom games (beta) can use the new `enabled_paths` load style
- **Europa Universalis V now starts with the playset you launch.** EU5 starts with the active playset of its own list (`playsets.json` in its user folder) and ignores the load file this app wrote, so the game kept starting with whatever playset it already had. Play now puts the mods into the game's playset with the same name as yours (a new one when the game has none), makes it the active one, and writes the flags the way the game does. Your other playsets in that file and the DLC choice are kept; the old file is saved as `playsets.json.bak`. Not yet confirmed on a real EU5 install: the new game log (next point) shows what happened if it still fails
- **A log per game.** `Documents\Ronin Mod Manager\RoninModManager-<game>.log` (for example `RoninModManager-eu5.log`) records what the app found when the game opened (folders, mod counts, the game's own playset file), then for every Play the playset and its mods in order, what the game's files said before and after the app wrote them, and what they say again 15 and 90 seconds later (this shows whether the game or its launcher put its own playset back), with the playset file itself and the files that changed in the game's user folder, so a file that decides which playset starts shows up. Always on, about 1 MB at most, your Windows user name is replaced by `<user>`. Settings > Problems shows the path; send that one file when a game does not start the way the app said
- **Faster scanning.** Definitions are found by looking only at braces, strings and comments (about twice as fast as reading every word, same results), file lists and file reads run on several threads when the disk is slow (a disk with antivirus, a network drive; a fast disk stays single-threaded because threads would only slow it), and mod folders are read the same way. The terminal now shows what it is doing: `listing files`, `reading files 4000 of 16000`, `comparing 800 mods`. On the test machine a cold scan of 800 mods and 16,000 files went from 11 s to 7 s on a fast disk; a slow disk gains more
- **One window after an update.** The Python edition runs in an Edge/Chrome app window that stays open when the old copy exits, so an update used to show two windows. Now the old window waits until the new copy has finished its start-up work, then closes itself (or, when it cannot, says it can be closed), and the new copy opens its own. The window the new copy opens belongs to a browser that was already running, so the app now ends by itself about 2.5 minutes after the last page is closed (pages say they are open every few seconds). The first update FROM a version older than this one cannot close its old window, so the new copy continues in that window instead of opening another
- **Start-up does the slow work first.** Before the window opens, the app reads the mod folders of the games you use, loads what it saved last time, and works out the conflicts of every playset, then opens the real interface with everything ready. Progress is printed in the terminal (run `py Mod-Manager-python.pyzw` from PowerShell to watch it; a double-click has no terminal, so the window simply appears once it is ready). The files it has read are saved between starts, but the conflicts are worked out again every time. That work is now shared out over a few worker processes (up to 6, by playset size) so it runs on several cores at once: on an 8-core PC with 33 playsets in three games, start-up went from about 40 s to 16 s, with the same answers. If a worker cannot start (the frozen exe) or fails, that game is checked the old way; `MODMANAGER_BOOT_PROCS=0` turns the workers off. Set `MODMANAGER_BOOT=0` to skip this pass
- The game logo shows at once: it is served straight from the file on your PC (it no longer waits for the game's mods to be read first) and the browser keeps it. No shield is drawn behind it any more, and a game with no logo shows nothing there. The Steam logo download is skipped for games with no Steam app id
- A copy running a nightly build follows the nightly builds first: the update notice and "Check for updates now" offer a newer nightly build (the banner says "Nightly build abc1234 is available"), and no longer offer the release of the version it is already on. A release with a higher version number is still offered. Settings > App & updates > Nightly builds has a new **Go back to the release** button for leaving the test channel

## 0.9.1 - Fast switching between big playsets
Clicking between playsets with many mods is now instant after the first time, and the window no longer seems to ignore clicks.

**How to install (Python edition only, no exe)**
- You need Windows 10 or 11, **Python 3.8 or newer** from python.org (keep "py launcher" ticked; check with `py --version` in PowerShell) and Edge or Chrome. Nothing else
- Download **`Mod-Manager-python.pyzw`** below and double-click it, or run `py Mod-Manager-python.pyzw`. Your playsets and settings are kept
- Already on 0.9.0? Use **Check for updates** in the app: it updates itself

**What changed**

- Clicking a playset shows it at once. Before, every click read every file of every mod again, and slow scans from earlier clicks piled up behind each other until the window seemed to ignore clicks
- The file/definition conflicts of each playset are kept: going back to a playset you already opened is instant
- A click stops an older scan nobody is waiting for. After start-up the app works out the other playsets quietly in the background; the first start with a big mod list is the slow one, and what it read is saved in `parse-cache.json.gz` in the app folder, so later starts only look for changes
- Coming back to the window no longer rescans everything: if no mod was added, changed or removed, nothing is redrawn or recomputed. The **Rescan** button still re-reads everything, including files edited inside a mod
- The mod folders are read without holding up other clicks
- Updater: an old copy that cannot be removed no longer blocks the next update (it uses `.old1`, `.old2`, ... instead)
- Installer: uninstalling also removes those leftovers
- "Built" dates of nightly builds and releases are shown in your own time zone with the exact time, down to the second (they showed the UTC date, which can be a day ahead)

## 0.9.0 - Python edition (no exe), add your own games (beta)
**How to install (this release is the Python edition only)**

What you need:
- **Windows 10 or 11**
- **Python 3.8 or newer** from python.org. Keep "py launcher" ticked in its installer (it is by default). To check what you have, open PowerShell and run `py --version`: if it prints `Python 3.8` or higher you are done; if it says "not recognized", install Python first
- **Edge or Chrome** (for the app window; both are normally already there). Nothing else: no pip packages, no exe

Steps:
1. Download **`Mod-Manager-python.pyzw`** from this release and put it anywhere you like (for example a folder in Documents)
2. Double-click it. If nothing happens or Windows asks what to open it with, run it from PowerShell instead: `py Mod-Manager-python.pyzw`
3. Updates: a banner offers **Update now**; the app downloads the new file, checks it against `SHA256SUMS.txt`, tests that Windows lets it start, and only then replaces itself. Your playsets and settings (`%APPDATA%\Ronin Mod Manager`) carry over from any earlier version

Why this edition exists: Windows Smart App Control blocks every program that is not signed, including this app's exe and installer, and the files cannot be signed yet. This edition has no exe of ours: Windows' own signed Python runs it. There is no installer and no exe in this release; copies of the exe cannot update themselves to it, so download the file by hand once. The first start unpacks about 1 MB into `%LOCALAPPDATA%\Ronin Mod Manager\pyz`. The app window opens through Edge/Chrome (the native window library of the exe is not part of this edition); if neither is found it opens in your browser.

What is new
- **Python edition.** One file, `Mod-Manager-python.pyzw`, started by the Python launcher. It updates itself like the exe does
- **Add a game (beta).** The game list ends with "＋ Add a game (beta)…". A form (with Stellaris and Imperator: Rome as unverified starting points, or a blank Paradox-style or Bannerlord-style game) defines a game from data: its Steam id, its folders in Documents and Steam, the file that lists mods, the folders to check for conflicts, an accent colour. The game then works like a built-in one (playsets, load order, conflicts, launcher import, Play). Edit or remove it under Settings -> Game. Every name is checked so a field can never point outside its folder, and the game's own files are never changed by the form
- **Check this game (beta)** in Settings -> Game, for every game: lists what the app found (install, base content, version, user folder, load file, Workshop folder, mods, launcher playsets, how Play starts the game) and what it was looking for where something is missing, with a button to copy the report
- **Bigger Settings window** (and the Add a game form): as wide as the page minus the playset list's width on each side, so the playset list stays visible on the left with the same space mirrored on the right
- **Safer self-update.** The downloaded file is started once (`--version`) before it replaces anything. If Windows refuses it (Smart App Control "Application Control policy has blocked this file", error 4551, or antivirus), nothing is changed and the page says why, instead of hanging at "Restarting..." with the blocked file already in place. If the new copy cannot start or ends at once after the swap, the previous version is put back
- A nightly build now says so plainly: an orange "NIGHTLY BUILD <id>" under the version, "(nightly build)" in the window title and in Settings

## 0.8.5 - checkboxes that always click, faster scan, activity log
- **Fix: the enable/disable checkbox sometimes ignored a click** (seen on 1440p screens). The box was tiny and sat inside a draggable row, so a slightly moving mouse started a drag instead of a click, and a list redraw (a late warning check, or the window regaining focus) between mouse-down and mouse-up removed the box under the pointer. Now the whole 30 px square around the box is clickable, a row is dragged only by its ⠿ handle, and a redraw waits until the mouse button is released
- **Faster conflict scan** (about 3x on a large mod list, same results): the file parser now tokenizes in C, per-file cache lookups use plain `os.stat`, and shared keys are grouped only when there is something to compare
- **Activity log** (nightly builds, or `MODMANAGER_ACTIVITY_LOG=1`): `RoninModManager-activity.log` records every request, scan, conflict check and update step with millisecond timestamps and durations, to find what is slow or stuck. See docs/19
- Removed unused imports and a leftover loop variable

## 0.8.4 - favourites, merge, library sort and tags, nightly builds
- **Nightly builds, experimental.** Settings -> App & updates -> Nightly builds installs the newest build of the branch being worked on, so changes can be tried before they become a release. A release is made from the exact commit that was tested (the release job warns if not). See docs/19
- **Favourites.** Star a mod (Library) or a playset (sidebar). Starred playsets stay at the top of the list; the library has "Favourites first" and a "★ Favourites only" button
- **Library sort by number of playsets:** "Most playsets first", with a "N playsets" count on every row
- **Merge:** in the Compare tab, "Merge both into a new playset" makes a new playset with every mod of both (this one's order first, a mod is enabled if it is enabled in either); neither playset is changed
- **Library sorting and tags.** Sort by Name, by Workshop then Local, by Tag, or (the new default) Workshop / Local and then tag, with a heading and count for each group (mods without tags last). A tag menu lists every tag with its count and shows only the mods that have it, and each row shows its first tags. The tags are read from each mod's own descriptor or metadata at every scan and also stored in the library file; your sort choice is remembered

## 0.8.3 - colour schemes and text size, No mods on top
- **Settings -> UI:** pick a colour scheme (Game look, Midnight, Parchment, Forest, Slate, Rose, High contrast) and a text size (Small to Extra large) for each game; "Use these for all games" copies them to the others
- The built-in "No mods" playset is now at the top of the sidebar
- In the load order a warning or error tag sits just left of the Workshop/Local tag, so that tag always ends the row

## 0.8.2 - Ronin Mod Manager, Europa Universalis V import, no empty playsets
- **New name: Ronin Mod Manager.** The window, installer, shortcuts and page titles use it. The app now keeps its data in `%APPDATA%\Ronin Mod Manager\` and its error log in `Documents\Ronin Mod Manager\RoninModManager-errors.log`. **Nothing is read from the old folders** (`modmanager`, `ck3mm`, `eu5mm`, `vic3mm`) any more, so this is a fresh start. The downloaded file names (`Mod-Manager-windows.exe`, `Mod-Manager-Setup.exe`) are unchanged so older copies can still update to this one
- **Europa Universalis V can import its launcher playsets.** The game keeps them in `playsets.json` in its folder in Documents (not in a database like the other games). Workshop and local mods are matched by their last folders, so it works on any drive and for any Windows user name
- **A built-in "No mods" playset instead of empty "Default" ones.** It is always listed under your playsets (pinned at the bottom of the sidebar), is never stored, and cannot be changed. Press Play on it to start the game with no mods, so you can tell whether a problem is a mod or the game or its launcher (Bannerlord still loads its official modules). A game with no playset of your own starts on it; the app no longer creates "Default" playsets by itself. Empty playsets called "Default" left by older versions are removed on start (a playset with mods, notes or an import origin is never touched)
- **Settings -> Erase all data (experimental)** deletes everything the app saved (playsets, library, backups, logos, presets, settings) after you type ERASE. The games' files, mods, saves and the error log are not touched
- The one-time copy of playsets from the old standalone managers (`ck3mm`, `eu5mm`, `vic3mm`) is removed

## 0.8.1 - fix the crash after updating
Fixes "No module named '_sqlite3'" that appeared when an older copy (0.5.0 and earlier) updated itself to 0.7.0 or 0.8.0. If you hit it, just start the app again; it works from then on.
- The old copy restarted the new one while still handing it its own unpacked files, which did not contain the database library the new version needs. The updater now starts the new copy with a clean environment so it unpacks its own files
- Reading the launcher's database no longer blocks the app from starting: if the database library is ever missing the app still opens and only the import reports a readable message
- Added tests for both
- Added `docs/18-more-games-plan.md`: the plan for Stellaris, Imperator: Rome, Civilization VI and Cities: Skylines (not built yet)
- macOS and Linux apps are not built for now (saved for later); releases contain the Windows app and installer

## 0.8.0 - Mount & Blade II: Bannerlord
Mount & Blade II: Bannerlord is now a supported game next to Crusader Kings III, Europa Universalis V and Victoria 3: its modules get playsets, dependency-aware auto-sort, one-click install from an archive and a Play button that starts the game with your module list.
- Modules are read from `<install>/Modules` and the Steam Workshop folder (SubModule.xml: required and optional dependencies, load-after rules, incompatible modules); official modules always load first
- A new playset starts with the official modules; Play runs `Bannerlord.exe /singleplayer _MODULES_*…*_MODULES_` with the enabled modules, or just a chosen part (Launch part…)
- The Import menu can bring in the launcher's last module selection (`LauncherData.xml`); Install mod… puts a module archive into `Modules` (official modules are never replaced)
- Not offered for this game because they do not apply: Conflicts tab, base-game comparison, save-version checks and per-playset save folders
- **Unverified on a real Bannerlord install**; docs/17-bannerlord.md lists what to check. Everything is built from other mod managers' open-source code and tested with fake installs
## 0.7.0 - import the playsets you already have
The new Import menu brings in the playsets that already exist in each game's own Paradox launcher, automatically when a game opens or on demand, so you do not rebuild them by hand. You can also hide the Import button if you do not use it.
- The launcher's database (`launcher-v2.sqlite`) is only ever read, from a temporary copy; load order, enabled/disabled state and the launcher's active playset are kept. Mods that are in a playset but not installed stay in it as "not installed" so they can be downloaded; mods that exist only on Paradox's own mod service are listed as not matched
- Pressing Import again adds only what is new (or what you deleted here); the automatic import never brings back a playset you deleted on purpose
- Settings → Playing has the same two switches (import automatically, show the Import button)
- New tests build launcher databases (including an older layout and a damaged file) and drive the menu in a browser
- Also in this release (version 0.5.1 was never published on its own): a mod folder Windows cannot open (WinError 448) no longer stops a whole game from loading; the error log moved to `Documents/Mod Manager/ModManager-errors.log`; a new app icon; eight Steam Workshop collections as ready-made presets (Victoria 3, Crusader Kings III, Europa Universalis V); the collection importer refuses a collection for another game; and every file the app reads or writes is now explicitly UTF-8, so names with accents or other scripts cannot break it on Windows

## 0.5.1 - one unreadable folder no longer breaks loading (shipped inside 0.7.0)
Fixes a crash where one mod folder Windows could not open stopped a whole game from loading, moves the error log into its own folder, and brings a new icon. It also adds eight Steam Workshop collections as ready-made presets (four for Victoria 3, three for Crusader Kings III, one for Europa Universalis V).


- Fixed: a mod folder Windows cannot open (for example a link or mount it does not trust, WinError 448) stopped the whole game from loading; such folders are now skipped, and a mod that points at one shows as missing
- The error log now lives in its own folder, `Documents/Mod Manager/ModManager-errors.log`; an older log in Documents is moved there
- New presets from Steam Workshop collections: Victoria 3 — Ultra Historical Mod Series, zw's Vic3 Mods, zw's Automated Vic3, Community Flavor Playlist; Crusader Kings III — Seastar's AGOT Collection, Small Maps, A Game of Thrones: The Definitive Collection; Europa Universalis V — Roman Empire Collection. `tools/make_preset.py` makes more from collection links
- Importing a collection now refuses one that belongs to another game and leaves out mods Steam has removed
- New app and installer icon (three stacked layers on indigo); `installer/make_icon.py` draws it
- New regression tests make each mod folder unreadable in turn, in every way a filesystem probe can fail, and check that loading, warnings, conflicts, the file tree and launching still work
- The same error repeated within 30 seconds is written once, and a window closed mid-answer is no longer reported as an error

## 0.5.0 - its own window
Mod Manager now opens in its own window instead of a browser tab, and "Check for updates" can download the new version and restart the app in one click.


- Opens in its own application window instead of a browser tab; closing the window quits the app. Windows and macOS use the system web view (WebView2 / WebKit) through pywebview; elsewhere an installed Edge, Chrome or Chromium is opened as a chromeless "app" window; the default browser is the last resort (`--browser` forces it)
- The Windows app has no console window and its own icon; startup failures are shown in a message box and written to the error log
- After an in-app update the new version opens its own window
- Settings → App & updates → **Check for updates now** now offers **Download and restart** (it no longer only links to the release page), with progress shown in the window
- Fixed: adding several mods quickly could silently lose one (changes now queue and each builds on the previous result)

## 0.4.0 - cleaner settings
The settings window is redesigned with side navigation, one card per topic, larger text and toggle switches, and there is now a Windows installer.


- Settings window redesigned: side navigation (Game, Storage, Playing, Downloads, App & updates), a card per topic, larger text, toggle switches and more spacing
- Windows installer (`Mod-Manager-Setup.exe`), MIT license, game logos always shown (downloaded once from Steam's public art if missing)

## 0.3.0 - downloadable, self-updating app
Mod Manager is now a downloadable app for Windows, macOS and Linux that can update itself from GitHub, and it writes problems to an error log you can send in.


- Single-file apps for Windows, macOS and Linux are built by CI and attached to each GitHub release with `SHA256SUMS.txt`
- **Update now**: the packaged app downloads the newest release, verifies the checksum, replaces itself and restarts (see docs/14)
- Error log in `Documents/ModManager-errors.log`; fixes for the "reading 'playsets'" error and logo flipping when switching games; conflict scanning moved off the critical path (faster loading)
- Compare tab no longer shows the previous comparison while loading

## 0.2.0 - the merge
One app for Crusader Kings III, Europa Universalis V and Victoria 3, replacing `ck3-mod-manager`, `eu5-mod-manager` and `vic3-mod-manager`.

- New `modmanager` package built on the VIC3 engine with a `Game` profile layer (`games.py`); per-game config, playsets, library, backups, theme
- Game switcher, setup dialog with install detection (Steam registry, libraries on any drive, renamed installs, pasted paths), per-game logos from the user's own files only
- Per-game load files (`dlc_load.json` / `content_load.json`) and entry styles; stub-game launch test for each game
- Conflicts: per-script-folder definition keys, `patch` kind for `INJECT:`, base-game comparison (lazy), `replace_path` also against the base game
- Metadata from `.metadata/`, `metadata/` or root `metadata.json`; `rel_type` or `type` relationships; dependencies by metadata id
- Cycles reported in manual mode too; damaged metadata reported per mod
- Presets (JSON) with a draft, **unverified** RICE stack for CK3; Workshop download via Steam page or optional steamcmd
- Presets: import a public Steam Workshop collection by link (one keyless request to api.steampowered.com, only when you press Import; nothing is downloaded); draft CK3 presets for Cultures Expanded and Princes of Darkness
- Conflicts: definition clashes now show which file each mod defines the key in
- Problems tab is now **Warnings**, with a gear that hides chosen kinds of warning (per game, saved in the browser)
- **Launch part…** starts the game with only the mods you tick (dependency helper; the playset is not changed)
- Install mods from `.tar`, `.tar.gz/.tgz`, `.tar.bz2`, `.tar.xz` as well as `.zip`, with the same safety rules (no links, scripts, traversal, bombs). `.7z`/`.rar` need non-standard-library code and are not supported
- Saves: by default every playset shares the game's normal save folder (a playset that had its own folder is un-linked on the next launch; its saves are kept where they were). "Own save folder" stays optional per playset
- Save-version guard: before starting, compares the game release (1.14 vs 1.15, patch releases ignored) with the one the saves were made on (read from the newest save's header when readable, otherwise the release of the last launch from this app) and asks before continuing. Setting: Settings -> warn about save versions
- Mod update check (Library tab, button only): Steam's last-updated time vs Steam's own local record; Workshop mods only
- Files tab: merged file tree of the playset with the winning mod per file; per-mod file tree in the details drawer showing what overrides what
- Fixed: Rescan on the Presets tab did not rescan the folders (installed counts stayed stale); preset ids re-checked against Steam's API, which caught and removed a wrong id ("Unique Building Plus")
- **Error log**: unexpected server errors, crashes and web-page script errors are written to `Documents/ModManager-errors.log` (follows OneDrive-redirected Documents); the page shows a red banner with the path
- Fixed: clicking while a game was still loading showed "Cannot read properties of null (reading 'playsets')"; switching games quickly could mix up logos/names (stale answers are now discarded)
- Faster: conflict scanning no longer blocks loading (load-order problems appear first, conflicts load behind), runs outside the global lock, file listing uses `os.scandir`, Windows drive probing limited to local drives
- Playsets imported (copied) from the standalone managers on first start; their share files still import; share files carry the game
- Enable all / disable all / prune; rolling `.bak` of the playset file; damaged playset file never overwritten
- App-wide settings split from per-game settings; `MODMANAGER_CONFIG_DIR`; `MODMANAGER_GITHUB_TOKEN`
- Dropped: bundled Paradox logo (CK3), automatic artwork fetch (EU5), the unapproved Tauri/Rust plan (CK3 docs)
- 244 unit/API/fuzz/stub-game tests, 4 browser end-to-end scripts; docs/00-13 rewritten for the merged app

Unverified on a real install: see docs/13-verification-checklist.md.

## Earlier history (standalone managers)
- VIC3 0.1.0: playsets, explained auto-sort, one-click fixes, conflicts, library, safe zip install, opt-in per-playset saves, update check, compare, CI
- EU5: install detection and setup dialog, base-game comparison, patch-aware conflicts, sharing
- CK3: Python prototype, drag-and-drop load order, file/definition conflicts
