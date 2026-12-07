<p align="center">
  <img src="tarkov-companion/tarkov_companinon_logo.png" width="96" alt="Tarkov Companion logo">
</p>

# Tarkov Companion

A small desktop app I made to have next to Escape from Tarkov: a live map that shows where you are,
and a quest tracker you can compare with your squad. One window, no account, no overlay on the game.

## What it does

- **Map**: take a screenshot in raid (Print Screen) and the map jumps to your position, with the
  direction you're facing, your trail, extracts and transits. It also picks the right map on its own
  by reading the game logs.
- **My quests**: your active quests, read from Tarkov's log files. Filter by trader or map, and tick
  the ones you're doing this raid so they stay pinned at the top.
- **Shared / Squad**: copy your progress code, paste it in Discord, add your friends' codes, and see
  which quests you all have active right now. Handy for planning a raid together.

It only *reads* your screenshot file names and the game's log files. It never touches the game or its
memory. It only goes online to download the maps, the quest list
and the wiki guides (public data), and nothing about you is ever sent anywhere.

## Download

Grab the latest zip from the [Releases page](https://github.com/AdnaneBJA/Tarkov-Companion/releases/latest),
unzip it anywhere and run `TarkovCompanion.exe`. Nothing to install.

- The first time you start it, it offers to download the maps and the quest list (a few minutes, only once).
- Windows SmartScreen might warn you because the .exe isn't signed: click "More info", then "Run anyway".
- Windows only (it reads Tarkov's files on your PC).

## Running from source

You need Python 3.10+.

```
cd tarkov-companion
pip install -r requirements.txt
python main.py
```

`build_exe.bat` builds the .exe into `tarkov-companion\dist\TarkovCompanion\`. More details for
developers are in [tarkov-companion/README.md](tarkov-companion/README.md).

## Credits

- Maps, extracts and quest data come from [tarkov.dev](https://tarkov.dev). The map images are
  CC BY-NC-SA 4.0, so don't use them commercially.
- Quest guides come from the [Escape from Tarkov wiki](https://escapefromtarkov.fandom.com).
- Fonts: IBM Plex Sans Condensed and IBM Plex Mono (SIL Open Font License, in `tarkov-companion/fonts/`).

This is a fan-made tool. It isn't affiliated with or endorsed by Battlestate Games.
Escape from Tarkov is a trademark of Battlestate Games.
