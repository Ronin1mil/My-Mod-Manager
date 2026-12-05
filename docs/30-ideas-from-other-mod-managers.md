# Ideas for Workers & Resources: Soviet Republic

Only what W&R itself does not do. Compared with Vortex, MO2, Irony, Skyve, r2modman, CurseForge, BUTR.
◐ = Ronin does part of it. ➕ = missing.

## What W&R already does itself (not ideas)
Read from `SOVIET64.exe` strings and `media_soviet/config.ini`:
- Loading a save: finds missing Workshop items and downloads them (`Save_CheckForMissingItems`, `SteamUGC DownloadItem`).
- Switches off an item that needs a DLC you don't own (`Workshop item … disabled - missing DLC`).
- `$INT DISABLESUBSCRIBED 0`: all subscribed items off at once. `DISABLEWORKSHOP`: Workshop off.
- In-game Workshop menu: upload items, open the Workshop page.

## Ideas, best first
| # | Idea | Have now | Why |
|---|---|---|---|
| 1 | **Workshop items on/off per playset** (game: all subscribed always load) | ➕ | test mods without unsubscribing; faster loads |
| 2 | **Game-build check for DLL mods**: TesmioLoader/GRML plugins name the exe build they support; warn when `SOVIET64.exe` differs | ➕ | game patch → plugin crash |
| 3 | **Native plugin safety**: list DLLs a mod ships, hash, "source available?" | ➕ | DLL = full PC access |
| 4 | **"Needs DLC" tag** on items the game will silently switch off | ➕ | no surprise missing buildings |
| 5 | **Workshop status**: removed from Workshop, abandoned, last update before game version X | ◐ "removed" = gone from disk only | stale mods found early |
| 6 | **Changelog view** for updated items | ➕ | know what changed before playing |
| 7 | **Plugin `.ini` editor** (Speed256x, TesmioLoader) | ➕ | no hunting for files |
| 8 | **`config.ini` per playset** (graphics, workshop flags) | ◐ launch args only | settings follow the playset |
| 9 | **TesmioLoader install steps** when a plugin is enabled | ➕ manual copy today | plugins do nothing without it |
| 10 | **Mod sections in the list** (buildings / vehicles / maps / scripts, collapsible) | ◐ type tag only | 100+ items stay readable |
