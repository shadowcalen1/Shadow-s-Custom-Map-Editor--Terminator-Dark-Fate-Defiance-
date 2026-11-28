# TDF Map Editor

A map editor for **Terminator: Dark Fate - Defiance**. Make a skirmish map from a real place, a heightmap or one of the
game's own maps: roads and bridges, buildings, foliage, water, cliffs, spawn slots and capture points. Then export it as a mod
the game loads, bake it in the game's official editor, and play.

## Start it

**From the Steam Workshop:** subscribe to the editor on its Workshop page, then run the small installer once:

1. Download this repository's `install` folder (or the whole repository).
2. Double-click `install\install.bat`. It adds **TDF Map Editor** to your Start menu and desktop. Nothing else changes.
3. Start **TDF Map Editor**. It finds the editor wherever Steam keeps it, and opens it in your web browser.

**From GitHub instead:** download the whole repository and double-click `Start map editor.bat`. Run `install\install.bat`
from inside that copy if you want the Start menu and desktop shortcuts too.

Keep the black window open while you edit; closing it stops the editor. Starting it again while it runs only opens the page.

If Windows warns about the files ("Windows protected your PC" or a blocked download), right-click the downloaded folder or zip,
choose **Properties**, tick **Unblock**, and try again. The only programs that run are Python's own (signed) `python.exe` and
two small scripts you can read: `Start map editor.bat` and `install\launcher.ps1`.

## Your maps

Your projects, settings and caches are in **Documents\TDF Map Editor**. Updating or unsubscribing never touches them.
Close the editor before Steam updates it.

Exports go into a mod in the game's `mods` folder; the editor finds the game in your Steam libraries (File › Preferences if not).

## Remove it

Run `install\uninstall.bat` (it removes the shortcuts), then unsubscribe on Steam or delete the folder. Your maps stay in
Documents\TDF Map Editor until you delete them.

## What's inside

- `tools\` the editor (a local web page and the map tools it runs)
- `python\` Python 3.13 (embeddable build) with numpy, scipy, Pillow and shapely
- `licences\` the licences of Python and those packages

Nothing from the game ships with the editor: it reads what it needs from your own game install. Map data downloaded for
**New map › A real place** comes from OpenStreetMap (© OpenStreetMap contributors, ODbL), USGS 3DEP and NAIP (US public
domain) and AWS Terrain Tiles (Mapzen; see their attribution).
