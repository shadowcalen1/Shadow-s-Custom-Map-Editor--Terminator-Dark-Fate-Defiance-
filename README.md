# TDF Map Editor

A map editor for **Terminator: Dark Fate - Defiance**. Make a map from a real place, a heightmap, one of the game's own maps or a map made with the official editor:
roads and bridges, buildings, foliage, water and cliffs; game modes (skirmish Domination 1v1 and 2v2, and Uprising Capture,
Domination, Total elimination and Convoy escort) with their starts, capture points and other zones; and units, including units
from mods you have installed; and your own mission scripts, edited as graphs. Then export it as a mod the game loads, bake it
in the game's official editor, and play.

## Get it

Two ways, from the [releases page](https://github.com/shadowcalen1/Shadow-s-Custom-Map-Editor--Terminator-Dark-Fate-Defiance-/releases/latest):

- **Steam Workshop + launcher** (updates come through Steam): subscribe to **TDF Map Editor** on the Steam Workshop, download
  `TDF_Map_Editor-Launcher_only_Steam-<version>.zip`, unzip it anywhere and double-click `Start TDF Map Editor.bat`. It installs
  nothing: it finds the editor wherever Steam keeps it and starts it.
- **Full download** (no Steam needed): download `TDF_Map_Editor-<version>.zip`, unzip it anywhere and double-click
  `Start map editor.bat`.

Nothing is installed either way. The first time it opens, the editor offers Start menu and desktop shortcuts; File ›
Preferences adds or removes them any time.

The editor opens in your web browser. Keep the black window open while you edit; closing it stops the editor. Starting it
again while it runs only opens the page.

If Windows warns about the files ("Windows protected your PC" or a blocked download), right-click the downloaded zip,
choose **Properties**, tick **Unblock**, and unzip again. The only programs that run are Python's own (signed) `python.exe`
and small scripts you can read: `Start map editor.bat`, and in the Steam launcher `Start TDF Map Editor.bat` and `launcher.ps1`.

## Exports

- **Quick export** puts the map into a mod so you can open and bake it in the game's official editor.
- **Final export › Game ready** makes a working mod: the map, its name and description in the game, its minimaps and, for
  Uprising, its place in a sector's battles. Tick **TDF Mod Manager support** so your map's name doesn't hide other map
  mods' names when players use the TDF Mod Manager.
- **Final export › Bare** writes only the map files, for your own campaign or scripts.

**Experimental:** a game mode with a different number of capture points, helicopter or artillery positions, patrol or
civilian stops, gathering zones or ambush spots than the game's own map has (marked in the editor). The editor rewrites the
game's script for that number; this has not been tested in every combination yet.

## Mission scripts

A **Custom** configuration has a mission script of its own, edited in **Script** mode as graphs; the export writes it as the
game's own trigger script. In **Gameplay › Configurations**, add a configuration with the mode Custom, choose what it
**Plays as** (an Uprising sector battle, a Skirmish, or a campaign mission that replaces one of the game's), then press
**Edit the script**. A map made from one of the game's maps (New map › Existing map) can start from that map's own script.
The editor only makes the map and its mission; putting a mission into a campaign of your own is up to your mod.

**The Trigger Graph** is the overview. Each trigger is an event:

- It **runs** when it is *listening* and its **Run when** is true; it fires Once, N times, or Repeat.
- **White wires are moments.** Start (the battle begins), a trigger's Started and Finished, and the Signals in its graph
  switch other triggers on (into **Listen**) or off (into **Stop**).
- **Blue wires are true/false.** Conditions (a unit in a zone, a group destroyed, a variable…) and logic (AND, OR, NOT,
  **First of**: whichever turns true first wins; **Latch**: once true stays true) go into **Run when**, or into **Until**,
  which switches a repeating trigger off for good. **Pulse** is a timer: true N seconds after its trigger is switched on,
  then N seconds after each run.

**A trigger's own graph** (double-click the trigger) is what it does, in order from its start: the game's actions, plus
**Branch** (True or False by a condition), **Loop**, **Wait**, **Wait until**, **Random** (one of N outputs), **Switch** (one
output per value of a variable), **Choice** (a question with an output per answer), **Objective** (show or hide an objective
and its marker), **Signal**, **End**, **Victory**, **Defeat** and **Side wins**. Actions that have a multiplayer form take
**For player**, so a message, marker or reinforcement goes to one seat only.

**Messages** (Script › Messages) holds the map's own messages, objectives and dialogs, with a `.wav` per line if you want a
voice. The game's own texts that the script uses are listed too; **Edit a copy** changes one for this map.

**Checking your work:**

- The **Problems** strip below the graph checks the script as you edit: errors (a zone the map lacks, an undeclared
  variable…) stop the export; notes don't.
- **Test logic** turns conditions into switches you click, so you can watch which triggers would run. Events such as a
  kill are moments: click **PULSE** to make one happen. In a trigger's graph, click a Branch, Random, Switch or Choice to
  pick the way the run goes.
- **View map** (M) shows the map below the graph; ⌖ beside a zone field lets you pick the zone there.
- Entries marked **untested** are not used by any of the game's own battles of that kind, so how the game takes them is not
  known.

**Good to know:**

- In a Skirmish, waits and timers start counting only when the battle itself starts; on Bridges that was about 40 seconds
  after the script's first actions ran.
- In a Skirmish, Victory means side 1 (seats 1 and 4) wins and Defeat that side 2 wins; Side wins picks the side. The seats'
  teams are `player`, `player2`, `player3` and `player4`.
- An event condition (a unit killed, a dialog that ended…) counts only for triggers listening when it happens.
- Keys: Tab adds a node (or drag from a pin into empty space: it comes wired); Delete removes; Ctrl+Z and Ctrl+Y undo and
  redo; Ctrl+C, Ctrl+V and Ctrl+D copy, paste and duplicate (also into another trigger's graph); F fits the view; Space+drag
  or the middle mouse pans; the wheel zooms; Esc goes back to the Trigger Graph. **Vertical** in the bar lays a trigger's
  graph out top to bottom.

## AI assistants (MCP)

The editor comes with an MCP server, **TDFDMapTools**, so an AI assistant that supports MCP (Model Context Protocol) can work
on your maps with you: open projects, read the map and its checks, look at any part of it as a picture, place and move roads
and buildings, set up zones, configurations and units, draw the minimaps and the Workshop picture, edit mission scripts, and
export. Editor work goes through the running editor (starting it if needed), so you see every change live in the page. **File › Preferences › AI assistants** shows the
command for your copy, ready to paste into any MCP client, with versions for Claude Desktop, Claude Code, and the ChatGPT
desktop app and Codex. The editor doesn't change any assistant's settings itself.

The editor's port (8780 unless another program needs it) is also in Preferences.

## Your maps

Your projects, settings and caches are in **Documents\TDF Map Editor**. Updating or unsubscribing never touches them.
Close the editor before Steam updates it.

Exports go into a mod in the game's `mods` folder; the editor finds the game in your Steam libraries (File › Preferences if not).

## Remove it

Unsubscribe on Steam or delete the folder (and the launcher's folder, if you use it). Your maps stay in
Documents\TDF Map Editor until you delete them.

## What's inside

- `tools\` the editor (a local web page and the map tools it runs)
- `python\` Python 3.13 (embeddable build) with numpy, scipy, Pillow and shapely
- `licences\` the licences of Python and those packages

Nothing from the game ships with the editor: it reads what it needs from your own game install (the unit list, icons and
outlines are made from it the first time you open Manage units, and kept in Documents\TDF Map Editor). Map data downloaded for
**New map › A real place** comes from OpenStreetMap (© OpenStreetMap contributors, ODbL), USGS 3DEP and NAIP (US public
domain) and AWS Terrain Tiles (Mapzen; see their attribution).
