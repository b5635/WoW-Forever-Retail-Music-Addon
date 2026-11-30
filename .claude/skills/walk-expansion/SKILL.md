---
name: walk-expansion
description: Walk through a retail WoW expansion's music with the user, zone by zone and dungeon by dungeon, playing each set from a local page and deciding where it goes in Forever. Use whenever the user wants to go through, step through or review an expansion's music, resume a walkthrough, or map Legion, Shadowlands, Dragonflight or similar stop by stop.
---

# Walk an expansion

The script does the lookups, so don't read the reports whole or scan `music/`. Set
`PYTHONDONTWRITEBYTECODE=1` when running it.

```bash
python tools/walkthrough.py expansions
python tools/walkthrough.py list <exp>
python tools/walkthrough.py next <exp>
python tools/walkthrough.py stop <exp> <n> --tracks
python tools/walkthrough.py decide <exp> "<set>" <map|skip|later> "<note>"
```

Add `--tracks` only when you need filenames, such as when only part of a set fits.

## Each stop

1. Run `next` with `RM_WALKTHROUGH_HTTP_PORT=8744` set, so the page's audio tags point at
   `http://localhost:8744/...` instead of `file://` (the built-in browser pane only snapshots `file://`
   pages — it can't play those). Start two local servers with `preview_start` from `.claude/launch.json`:
   `walkthrough-music` (serves `RM_MUSIC_DIR` from `.env` on port 8744, via `tools/serve_walkthrough.py`) and `walkthrough-page` (serves `.walkthrough/`
   on port 8743). Then `navigate` the pane to `http://localhost:8743/<expansion>.html`. Give the user the
   sets to decide. Don't repeat the whole list if the page shows it.
2. For each undecided set, start from the places, not the set name. Set names are arbitrary labels, so never
   judge a fit from a mood word in one. Read the set's `retail:` list (zone and every subzone or interior that
   plays it, from retail's `AreaTable`/`WMOAreaTable`) and work out what those places are in the lore: who lives
   there, what happened there, what it looks like. Say whether the lore comes from your own knowledge or a source
   you checked. A set with `no retail place` has only its name to go on, so say the pick is weak. Then check
   names against `reports/areas.csv` with a targeted search and come up with 2-4 candidate Forever places (plus
   "skip") that match those places. Forever is the reference, and `retail:` in the output is only
   context. Present them with `AskUserQuestion` as a pick list (radio-button style) — the tool already adds
   an "Other" option for a free-text place, so the user can type their own instead of picking yours. Label
   what comes from Forever's tables and what is your theme pick.
3. Let the user decide. You can't hear the music, so their ear wins.
4. Apply the decision using the `map-music` rules, with a `note` on every row, but **don't rebuild yet**:
   - **Whole set:** a `suggestions.csv` row.
   - **Part of a set:** `file:` rows for the tracks that fit, or `unchecked.csv` for those that don't.
   - **Battle, boss or PvP set:** retail-set rows skip these, so use `file:` rows if the user wants one. They
     aren't required decisions, and `next` doesn't wait for them.
5. Record it with `decide`: `map`, `skip` or `later`. Never remove rows to skip something.
6. Move straight to the next stop (`next`) without rebuilding. Keep batching stops this way across the
   session — rebuilding after every stop burns tokens for no benefit, since nothing reads the mapping
   output until the user wants to check progress or stop walking.

Rebuild only when the user says to stop, wants to check results, or asks for a status check — one
`cmd //c "tools\mapping.bat nopause"` covering everything decided so far. Report warnings and what changed
across the whole batch. Reports (and the page's "used" labels) are only current after that rebuild, so don't
claim a track is "now used" before running it.

## Saying what's true

- Zone stops come from the retail places that play each set, so they follow real zones. Retail reuses sets,
  so a list can include another expansion's or a dev map's places: ignore those. The expansion, dungeon and raid
  groupings are still parsed from set names and music folders, so they can be wrong. Sets it can't place are
  listed by `expansions`.
- Whether a dungeon interior name fires in game can only be confirmed in game with `/rm`.
- End with what the player must do: `/reload`, or a **full restart** if any audio file is new since the game
  started.
