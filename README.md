# TDF Map Editor

A map editor for **Terminator: Dark Fate - Defiance**. Make a map from a real place, a heightmap or one of the game's own maps:
roads and bridges, buildings, foliage, water and cliffs; game modes (skirmish Domination 1v1 and 2v2, and Uprising Capture,
Domination, Total elimination and Convoy escort) with their starts, capture points and other zones; and units, including units
from mods you have installed. Then export it as a mod the game loads, bake it in the game's official editor, and play.

## Get it

Two ways, from the [releases page](https://github.com/shadowcalen1/Shadow-s-Custom-Map-Editor--Terminator-Dark-Fate-Defiance-/releases/latest):

- **Steam Workshop + installer** (updates come through Steam): subscribe to **TDF Map Editor** on the Steam Workshop, download
  `TDF_Map_Editor_Installer-<version>.zip`, unzip it and double-click `install.bat`. It adds **TDF Map Editor** to your Start
  menu and desktop; the shortcut finds the editor wherever Steam keeps it.
- **Full download** (no Steam needed): download `TDF_Map_Editor-<version>.zip`, unzip it anywhere and double-click
  `Start map editor.bat`. Run `install\install.bat` from inside it if you want the Start menu and desktop shortcuts.

The editor opens in your web browser. Keep the black window open while you edit; closing it stops the editor. Starting it
again while it runs only opens the page.

If Windows warns about the files ("Windows protected your PC" or a blocked download), right-click the downloaded zip,
choose **Properties**, tick **Unblock**, and unzip again. The only programs that run are Python's own (signed) `python.exe`
and two small scripts you can read: `Start map editor.bat` and `install\launcher.ps1`.

## Exports

- **Quick export** puts the map into a mod so you can open and bake it in the game's official editor.
- **Final export › Game ready** makes a working mod: the map, its name and description in the game, its minimaps and, for
  Uprising, its place in a sector's battles. Tick **TDF Mod Manager support** so your map's name doesn't hide other map
  mods' names when players use the TDF Mod Manager.
- **Final export › Bare** writes only the map files, for your own campaign or scripts.

**Experimental:** a game mode with a different number of capture points, helicopter or artillery positions, patrol or
civilian stops, gathering zones or ambush spots than the game's own map has (marked in the editor). The editor rewrites the
game's script for that number; this has not been tested in every combination yet.

## Your maps

Your projects, settings and caches are in **Documents\TDF Map Editor**. Updating or unsubscribing never touches them.
Close the editor before Steam updates it.

Exports go into a mod in the game's `mods` folder; the editor finds the game in your Steam libraries (File › Preferences if not).

## Remove it

Run `uninstall.bat` from the installer (it removes the shortcuts), then unsubscribe on Steam or delete the folder. Your maps stay in
Documents\TDF Map Editor until you delete them.

## What's inside

- `tools\` the editor (a local web page and the map tools it runs)
- `python\` Python 3.13 (embeddable build) with numpy, scipy, Pillow and shapely
- `licences\` the licences of Python and those packages

Nothing from the game ships with the editor: it reads what it needs from your own game install (the unit list, icons and
outlines are made from it the first time you open Manage units, and kept in Documents\TDF Map Editor). Map data downloaded for
**New map › A real place** comes from OpenStreetMap (© OpenStreetMap contributors, ODbL), USGS 3DEP and NAIP (US public
domain) and AWS Terrain Tiles (Mapzen; see their attribution).
