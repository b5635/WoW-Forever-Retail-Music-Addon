# Retail Music

Adds retail's zone music to WoW Forever. Each place shuffles retail's tracks with
Forever's own, plus music shared by subzones that play the same Forever tracks; where
there's nothing to add, the game plays its music as usual.
Type `/rm` in game for what's playing, `/rm help` for the commands. The settings are under
Options > AddOns > Retail Music, or `/rm options`.

A subzone with music of its own plays only that, as in the game; one with none plays its
zone's. "Subzones also play zone music" in the settings mixes the zone's in as well.

Retail's tracks play from the game's `_forever_\sound\music` folder, not from the addon's, so
the addon needs that folder in place. Restart the game after adding files to it: `/reload`
doesn't find new files.

## Setup and install

Copy `.env.example` to `.env` (it's not committed) and set the paths for your machine:

| Setting | What it is |
|---|---|
| `RM_MUSIC_DIR` | The game's `sound\music` folder, which the Python tools read |
| `RM_ADDON_DIR` | Where `tools\deploy.bat` installs the addon |

- `tools\deploy.bat` copies the addon's files to `RM_ADDON_DIR`, overwriting them and deleting
  nothing. Then `/reload`, or restart the game if the addon is new there. Under Program Files it
  may need to run as administrator.
- `tools\package.bat` builds `dist\RetailMusic-<version>.zip` for CurseForge, with the version from
  `RetailMusic.toc`. The zip holds only the addon, not the music, so players need the music in
  their own `sound\music` folder.

## What's mapped

Run `tools\mapping.bat`, then open `reports\`:

| File | Shows |
|---|---|
| `summary.txt` | The totals, and each zone at a glance |
| `areas.csv` | Every Forever zone and subzone: its music, and what the addon adds |
| `tracks.csv` | Every file in `sound\music`: where it plays, or that it's unused |
| `retail_sets.csv` | Every retail music set: how much is used, to find more to suggest |
| `categories.csv` | Every group of subzones with the same Forever music: how many, and its tracks |

## Hearing it without the game

Run `tools\music_tester.bat` to play each zone and subzone's music from `Data\Data.lua`,
shuffled as in game. Forever's tracks that aren't in `sound\music` can only play in game: they're
greyed out, and logged when the shuffle rolls them. Pick a category to list only its subzones;
the subzone list shows each one's category in brackets. The Categories tab lists a category's
tracks and the subzones using it, and plays from it alone.

Each track shows how it got there, under Mapped: `Retail` is Blizzard's own table for that place,
`AI` is a pick made for this addon, and `Forever` is the game's own. The Why column says why, or
`N/A` if no reason was recorded; scroll across for a long one.

Untick a track to stop it playing. "Unticking applies to" says what for: the zone, the subzone or
the category. A category track is unticked for every subzone using that category, so it can only
be ticked or unticked in the Categories tab. A subzone without music of its own shows its zone's
tracks, so unticking one of those is for the whole zone.
It saves to `mapping\unchecked.csv` and rebuilds `Data\Data.lua` at once; `/reload` in game to hear
it. Unticking a Forever track does nothing where the addon stays out, as the game then plays it.

## Changing the mapping

Edit these, run `tools\mapping.bat`, then `/reload`:

- `mapping\suggestions.csv`: theme picks for music retail doesn't place in vanilla zones. A
  `file:` pattern picks files in `sound\music` directly, such as the Warcraft 3 tracks in `sound\music\warcraft3`.
  On a subzone with no music of its own, those tracks add to its zone's music instead of replacing it.
- `mapping\categories.csv`: groups of subzones with the same Forever tracks, and retail music for each.
- `mapping\overrides.csv`: music to leave out, such as sets that sound post-Cataclysm, and
  subzones to keep out of a category.
- `mapping\unchecked.csv`: tracks unticked in the tester, for one place or category.

## Where the mapping comes from

Blizzard's own tables for retail and Forever, cached in `mappings\` so nothing
needs downloading again. After a new Forever build, refresh them with:

```bash
python tools/fetch_mappings.py --refresh
```

```bash
python tools/fetch_forever_lengths.py
```

Tables are from [wago.tools](https://wago.tools), file names from
[wow-listfile](https://github.com/wowdev/wow-listfile).
