# Tarkov Companion

Tarkov Mapper (live position on the map) and Shared Quests (quest tracker with
friends) in one window. Switch pages with the rail on the left (Map, My quests, Shared,
Squad, Settings; Ctrl+1…5).

## Run it (development)

- PyCharm: pick the **Tarkov Companion** run configuration (top right) and press ▶,
  or right-click `main.py` > Run.
- Terminal: `python main.py`

Needs Python 3.10+ with PySide6 (`pip install -r requirements.txt`).
Changes to the code show up the next time you run it: no installer, no build.

## Build the .exe (to share)

Run `build_exe.bat` (double-click, or from PyCharm's terminal). If it can't find
the right Python, pass it: `build_exe.bat "C:\path\to\python.exe"`.

Result: `dist\TarkovCompanion\`. Zip that **whole folder** and send it; your friend
unzips it anywhere and runs `TarkovCompanion.exe`. Nothing to install.
Windows SmartScreen may warn the first time (unsigned .exe): "More info" > "Run anyway".

The build includes your downloaded maps and quest list, but **not** your config
files (name, friends' codes, folders, window position): your friend starts fresh.

## Files

| Path | What |
|---|---|
| `main.py` | the window with the two tabs (entry point) |
| `tarkov_mapper/` | map tab: `mapper.py` (UI), `core.py`, `setup_maps.py` / `setup_data.py` (downloads) |
| `tarkov_mapper/config.json`, `maps_cache/` | map settings and downloaded maps |
| `quests/` | quests tab: `quests_app.py` (UI), `quests_core.py`, `setup_quests.py` (download) |
| `quests/config.json`, `data/quests.json` | quest profile/friends and downloaded quest list |
| `companion.json` | window position and last tab |
| `theme.py`, `logo.py`, `fonts/` | the look (design B "Field"): palette, stylesheet, logo, IBM Plex fonts (OFL) |

Tests: `python -m unittest discover -s tarkov_mapper/tests` and
`python -m unittest discover -s quests/tests`.

Update the maps after a game patch: `python tarkov_mapper/setup_maps.py`.
Update the quest list: Quests tab > Settings > "Update from tarkov.dev".

Map images are CC BY-NC-SA 4.0 (tarkov.dev): fine to share with friends, don't sell
it or publish it with the maps included.
