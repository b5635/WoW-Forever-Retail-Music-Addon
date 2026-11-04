---
name: trace-music
description: Answer questions about what plays where in the RetailMusic addon and why, by tracing the Forever and retail tables, reports and Data.lua. Use whenever the user asks why a track plays somewhere, how a place got linked to a category, whether a zone, subzone or interior has music, whether WoW Forever has a place at all, how many tracks are mapped or unused, or how the subzone rules behave. Read-only; use map-music to change anything.
---

# Trace music

The user asks these often, and usually wants a direct answer in the first sentence. Change nothing.

## Where to look, cheapest first

1. **`reports/areas.csv`**: every Forever zone and subzone, its music, and what the addon adds.
2. **`reports/tracks.csv`**: every file in `music/`, where it plays, or that it's unused.
3. **`reports/retail_sets.csv`**: retail sets, how much of each is used, and which tracks are in them.
4. **`reports/categories.csv`, `summary.txt`**: groups and totals.
5. **`mapping/*.csv`**: the rule that caused a pick, with its `note`.
6. **`Data/Data.lua`**: what actually ships. Entries with `o=0` and nothing suggested, or `{}`, add nothing.
7. **Cached tables** (`MAPPINGS` in `tools/rm_mapping.py`, then `forever/` and `retail/`): `AreaTable`,
   `WMOAreaTable`, `ZoneMusic`, `SoundKitEntry`. Use these for existence questions.

To trace a surprising track, go track → `tracks.csv` → the set → the rule in `mapping/` that added the set.

## Distinctions that decide the answer

- **Does Forever have it?** In `AreaTable` means a subzone. Only in `WMOAreaTable` means an interior name,
  not a subzone. Retail may have made it a full subzone (Cleft of Shadow is an example). Check names
  loosely, since the singular or plural can differ.
- **Has music?** `ZoneMusic=0` means none of its own. Falling back to the parent zone is how the client is
  understood to work, which the tables don't show.
- **Counts:** say what's being counted. Name-based counts across all buildings overstate gaps. Filter out
  dead entries such as `UNUSED` and `Delete ME`.
- **Zone names:** look before concluding something is missing. "Barrens" is listed as "The Barrens".
- **Tester or addon:** the tester's toggles are preview-only.

## Answering

Lead with the answer, as a plain yes or no if that's what was asked. Cite `file:line` where it helps. Label
the source of each claim: Forever's table, retail's table, this addon's code, or your understanding of the
client. If only the game can settle it, say so and give the check: stand there and type `/rm`.

If the answer reveals a mistake in the mapping, say so and offer the fix, but don't make it unasked.
