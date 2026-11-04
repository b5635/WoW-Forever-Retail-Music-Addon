---
name: map-music
description: Change which music plays where in the RetailMusic addon by editing mapping/suggestions.csv, categories.csv, aliases.csv, overrides.csv or unchecked.csv and rebuilding. Use whenever the user wants to add, suggest, sprinkle, move, exclude, alias or untick tracks for a zone, subzone, interior, town or category, wants ideas for unmapped music, or says something like "add orc music to every orc town", even if they don't mention the CSV files.
---

# Map music

Source of truth is `mapping/*.csv`. `Data/Data.lua` is generated, so never edit it.

## Pick the right file

| The user wants | Edit | Row |
|---|---|---|
| A retail set in a place | `suggestions.csv` | `Ashenvale,,Val.?sharah.*(Walk\|General),1,Val'sharah's forests` |
| Specific files from `music/` | `suggestions.csv` | `Stormwind City,,file:^warcraft3/wc3_frostmourne\.,1,Warcraft 3 human music` |
| Retail music for a shared-track group | `categories.csv` | `Mystery,retail_set,^Zone-50-Cave-GenericWalk$,1,generic caves` |
| Specific files for a shared-track group | `categories.csv` | `Dark Forest,file,^battleforazeroth/mus_81_islands_darkforest_a\.mp3$,1,Havenswood's dark woods` |
| A place that should also count as having a Forever set | `aliases.csv` | `Orgrimmar,,Zone-Orgrimmar,1,"Forever's interior row says this set"` |
| A track to stop playing in one place or category | `unchecked.csv` | `category,Jungle,citymusic/stormwind/stormwind01-moment.mp3,"reason"` |
| A set, track or place left out everywhere | `overrides.csv` | `exclude_set`, `exclude_track`, `exclude_place`, `no_category` |

For one-place removals, prefer `unchecked.csv` (or `enabled=0` for your own row). The user wants tracks
kept and visible, so don't delete rows that carry a track they might want back.

## Steps

1. **Propose before a broad or themed change.** If the user asks where music would fit, list places and
   tracks and let them react. They often adjust: "no human music in undead zones". If they gave explicit
   instructions, just do it.
2. **Check what a pattern actually brings in.** A retail set adds every track in it. Stranglethorn's sets
   carry Stormwind tracks, which is how Stormwind music reached the Jungle category. Look the set up in
   `reports/retail_sets.csv` and flag tracks that don't belong. Battle, boss and PvP sets are skipped automatically.
3. **Check the place name** against `reports/areas.csv`. In game, matching is by exact name. Beware of
   "The Barrens" style names, and of retail-only subzones.
4. **Fill in `note`.** It becomes the Why column in the tester, so give the actual reason.
5. **Back up, rebuild, compare.** Copy `Data/Data.lua` and `reports/areas.csv` to the scratchpad, run
   `cmd //c "tools\mapping.bat nopause"`, read any warnings, and confirm that only the intended places changed.

## Rules that affect picks

- On a subzone with no music of its own, `file:` tracks **add to** its zone's music. On one with its own,
  they join that subzone's list, and it then doesn't hear the zone's music by default.
- Zones never belong to a category, and subzones need their own Forever set to join one.
- Interiors come from `WMOAreaTable`. A new interior name can be mapped, but whether the game reports that
  name there can only be confirmed in game with `/rm`.
- **Sprinkle for variety.** When a set fits several places, don't give every place the whole set. Split its
  tracks across them with one fixed `file:` row per track or small group: 4 tracks and 4 places means 1 track
  each. With fewer places than tracks, each place gets more, so as many tracks as make sense get used. Use a
  whole-set row only when the set fits just one place.
- Respect faction and race fit. Undead places get undead music, not human. Use the album's own labels where
  it has them (Lordaeron Fall and Frostmourne are labeled Alliance).
- "Random" picks are written out as fixed rows so they don't reshuffle on every rebuild.

## Report

State how many places and tracks changed, with a compact table, and list any pick you had to interpret.
Say the picks haven't been listened to. End with what the user must do: `/reload`, or a **full restart** if
any audio file is new since the game started.
