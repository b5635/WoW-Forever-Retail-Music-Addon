---
name: verify-addon
description: Check a RetailMusic change as far as possible without the game, using before/after data comparison, a Lua simulation of Core.lua and a hidden run of the Tkinter music tester. Use after changing Core.lua, tools/*.py, Data generation, the music tester GUI or the subzone and category rules, and before telling the user a change works.
---

# Verify the addon

Claude can't run WoW or hear audio, and this machine has no Lua interpreter on PATH. Do what's possible, then
say exactly what remains. Put all test scripts in the scratchpad, not the project.

## Pick the checks that fit

**Mapping or build change**
1. Copy `Data/Data.lua` and `reports/areas.csv` to the scratchpad first.
2. Run `cmd //c "tools\mapping.bat nopause"` and read any warnings.
3. Diff before and after, and confirm that only the intended places changed. Report counts, with one named example.

**Rule change in `Resolve`**
1. Confirm `Core.lua` `Resolve` and `tools/music_tester.py` `resolve` were changed together.
2. Run old and new `resolve` across every subzone and classify the results: unchanged, lost tracks, gained tracks.
   Check the numbers make sense and name an example, such as Boulder Lode Mine in The Barrens.

**`Core.lua` change**
1. Install `lupa` into the scratchpad with `python -m pip install --target <scratchpad>/pylibs lupa`.
   That at least syntax-checks the file.
2. Run `Core.lua` with a stubbed WoW API (`PlayMusic`, `StopMusic`, `GetSubZoneText`, `GetMinimapZoneText`,
   `C_Timer`, `Settings`, and so on) against the real `Data/Data.lua`, and exercise place changes and `/rm`.
3. A pass shows the logic runs. It doesn't show that sound plays or that the options panel looks right.

**Tester GUI change**
1. Import `music_tester.py` with `PYTHONDONTWRITEBYTECODE=1` and build the real window hidden.
2. Drive it: load all zones and subzones, click rows, and check tags, columns and `unchecked.csv`.
3. If the test writes `mapping/unchecked.csv`, restore the file afterwards and rebuild, so test clicks don't
   leave the user's data changed.
4. Screenshot the window if layout matters. Otherwise say you checked values, not looks.

**Track lengths**
`ffprobe` is the reference. Windows MCI can report wrong lengths for VBR MP3s (Lordaeron Fall showed 14:52
for a 3:59 track), so don't trust a player readout over `ffprobe`.

## Report

State what you ran and what passed, then what wasn't covered. Typical gaps are in-game playback, listening to
the picks, and the panel's look. If the user should test in game, give the exact steps: `/reload` or a full
restart, where to stand, what `/rm` should show, and ask them to send the output or any error.
