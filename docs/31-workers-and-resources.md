# Workers & Resources: Soviet Republic — quick guide

## Start
1. Run the app, pick **Workers & Resources** at the top left.
2. Pick a playset on the left, press **Play**.
3. The game starts straight away: no setup menu. Ronin starts `SOVIET64.exe` (DirectX 11.1) itself.

## Graphics… (next to Play)
The game's own setup menu, inside Ronin. Same choices, written to `media_soviet\config.ini` (only those lines).
- **Display Settings:** Version (DirectX 11.1 = `SOVIET64.exe`, 11.0 = `SOVIET.exe`; low FPS on 11.1 → try 11.0), Resolution, Monitor, Windowed, V-Sync, Language.
- **Quality Settings:** Draw Distance, Shadow Quality, Particles, Trees, Terrain Depth, Depth of Field, Clouds, Ambient Occlusion, Grass, Anti-Aliasing. **Quick: Low / Normal / High / Very High** sets them all at once (Ronin's own presets).
- **Save**, or **▶ Play and save**. Close the game first: it writes config.ini again when it quits.
- Speed256x needs DirectX 11.1.

## Playsets
A playset = which mods are on. The game itself has no such list: it loads every subscribed item.

| Playset | For |
|---|---|
| Newbie | First game. 2 starter maps + cheap small buildings. |
| Learn the economy | Near vanilla. |
| Mega city – Filozošsko 30 km | Big map (30×30 km) + all buildings/vehicles. |
| Mega city XL – Hope County 60 km | Biggest map (60×60 km). From 2023: may break. |
| All mods | Everything. Same as the game without the app. |

**No mods** = vanilla.

## What Play does
- Some Workshop items off → sets `DISABLESUBSCRIBED 1` in `media_soviet\config.ini` and links the ones you want into `media_soviet\workshop_wip` (nothing copied).
- All on → sets it back to 0, removes the links.
- Your own folders in `workshop_wip` are never touched.
- Something looks wrong in game? Play **All mods** once → game back to normal.

## Library buttons
- **✓ Up to date only**: shows mods updated since the newest game version. The box next to it picks the version (1.2, 1.1 …) or "last 12 months". Dates: from Steam. Older ≠ broken.
- **Check mod updates**: asks Steam if a newer version exists.
- **Add all shown**: puts everything on screen into the playset.

## Don't
- Don't run a mod's `Install-Mod.bat`, `.cmd`, `.exe`. They change game files or inject DLLs.
- Don't copy mod files over game files (Improved customs, Better trees). Game updates break them; Improved customs would drop Space Program cargo from customs.
- GRML, AdaptiveSimSpeed, CustomsSpeedControl: unreviewed DLL mods. Avoid.

## Speed256x (fast-forward up to 300x, auto-pause)
- Settings → Playing → **Speed256x**. Off by default.
- **Install** copies `Speed256x.dll` + `Speed256x.ini` from the folder you give (the Speed256x build's `dist\Speed256x\plugins`) into the app's own folder. **Update** keeps your settings. Never from a Workshop folder. The SHA-256 of the DLL is shown.
- Switch on, press Play. Once the game window opens, the app loads the DLL into `SOVIET64.exe` (no TesmioLoader, nothing written to the game folder). A toast and the game log say if it attached. A game that was already running is left alone.
- Speed and stop conditions: the checkboxes under the switch (they edit `Speed256x.ini`; other keys stay as they are). In game: **>>** = fast-forward; `Ctrl+Shift+T` turbo on/off.
- Antivirus may flag the loading step. Not tested in game yet.

## Good to know
- Map: vanilla 20×20 km, 16×16 km buildable. Big maps stretch the same terrain → less detail, some bugs (minimap, ships).
- No population cap. The limit is your CPU (one core). Big blocks + trains beat small houses + cars.
- Details: [02-game-notes.md](02-game-notes.md) (how it works), [30-ideas-from-other-mod-managers.md](30-ideas-from-other-mod-managers.md) (what's next).
