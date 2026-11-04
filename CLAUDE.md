# RetailMusic

A WoW Forever addon (client close to WoW Classic, `## Interface: 16001`) that adds retail's zone
music alongside Forever's own, plus AI theme picks and Warcraft 3 tracks. It augments the game's
music rather than replacing it. See `README.md` for the player-facing guide.

## Layout

| Path | What it is |
|---|---|
| `Core.lua` | The addon: place detection, shuffling, fades, `/rm`, the options panel |
| `Data/Data.lua`, `Data/TesterInfo.json` | **Generated.** Never edit by hand |
| `mapping/*.csv` | The hand-edited source of the mapping: `suggestions`, `categories`, `overrides`, `unchecked` |
| `tools/rm_mapping.py` | Mapping logic, used by `build_data.py` and `mapping_report.py`. Offline only |
| `tools/music_tester.py` | Tkinter GUI to preview music outside the game. It also writes `unchecked.csv` |
| `tools/fetch_*.py` | The only tools that touch the network |
| `mappings/` | Cached Blizzard tables and track lengths (not `mapping/`, the hand-edited CSVs). Don't re-download them |
| `reports/` | Generated. Use these to answer questions: `areas.csv`, `tracks.csv`, `retail_sets.csv`, `categories.csv`, `summary.txt` |
| `music/` | 12 GB, about 6,900 files. Don't list or scan it casually |
| `.resources/` | Third-party music addons, for reference only |

Not a git repo, so copy a file to the scratchpad before a risky edit if you need a before/after.

## Commands

```bash
cmd //c "tools\mapping.bat nopause"
```

Rebuilds `Data/` and `reports/`. Needs Python and ffmpeg/ffprobe on PATH. Warnings print during the
build and appear under `WARNINGS` in `reports/summary.txt`.

```bash
tools/music_tester.bat
```

Opens the tester. Its "Reload Data.lua" button reloads data only, so code changes need a tester restart.

Set `PYTHONDONTWRITEBYTECODE=1` when importing the tools from a script.

## What players must do after a change

- **Mapping or `Core.lua` change:** `/reload`.
- **New files in `music/`:** a full game restart, because `/reload` doesn't find them. Always say which one applies.

## Behaviour to preserve

- **Subzones:** a subzone with its own music plays only that, as the base game does (a Barrens cave plays
  only its cave music). One with none plays its zone's. The "Subzones also play zone music" setting
  (`/rm zonemusic`, off by default) relaxes this.
- **Categories:** groups of subzones that play exactly the same Forever tracks. Only subzones with their
  own Forever set belong. Zones never have a category. Group by shared tracks, not by mood or place type.
- **Keep in sync:** `Resolve` in `Core.lua` and `resolve` in `tools/music_tester.py` must implement the
  same rule. Change both together.
- **Tester toggles are preview-only.** They don't affect the addon. Only unticking writes through to it.
- **Tester track list:** a `Mapped` column (`Retail`, `AI`, `Forever`) and a visible `Why` column (`N/A` if
  unrecorded), not a tooltip. Category tracks can be ticked only in the Categories tab and are grayed out elsewhere.
- **In game, matching is by name:** `GetSubZoneText`/`GetMinimapZoneText` against names in `Data.lua`, not IDs.
- **Forever tracks** play from the game by file ID, so `music/` copies aren't needed for playback. Lengths
  matter because `PlayMusic` loops and the addon times each track.

## Working with this user

- **Answer the question asked.** Many questions here want a plain yes or no first, sometimes literally
  ("simple yes or no"). Give detail only after that.
- **Don't delete; disable.** Untick a track or set `enabled=0` rather than removing it, and keep downloads.
- **Record why.** Every AI pick needs a `note`, because that's what the Why column shows.
- **Be exact about what was checked.** Say whether a claim comes from Forever's tables, retail's tables,
  your understanding of the client, or a test. Nothing here can run the game or listen to a track, so say
  so. Don't imply a table entry proves what the game does in that spot.
- **Forever is the reference.** Use its `AreaTable`/`WMOAreaTable` for what exists there. Retail data only
  supplies music. Say when a name is a retail-only subzone, or an interior rather than a subzone.
- **Keep `README.md` current** when behaviour, the tester or the workflow changes. It's the user's manual.
- **Other sessions may be running in this folder**, including long downloads. If files or folders change
  under you, check before assuming. If a download is running, tell the user to rebuild when it finishes.

## Skills

`map-music` (change what plays where), `trace-music` (answer why something plays or doesn't),
`download-music` (add audio to `music/`), `verify-addon` (check a change without the game).
