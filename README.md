# Retail Music

Adds retail's zone music to WoW Forever. Each place shuffles retail's tracks with
Forever's own, plus music shared by subzones that play the same Forever tracks; where
there's nothing to add, the game plays its music as usual.
Type `/rm` in game for what's playing, `/rm help` for the commands. The settings are under
Options > AddOns > Retail Music, or `/rm options`. Its Places page lists every place with music,
under Dungeons, Raids, Capitals, Battlegrounds and Zones, with track counts. It's read-only.

A subzone with no music of its own plays its zone's. One with music of its own depends on two
settings, both also in the tester:

- "Subzones without a category play zone music" (`/rm uncategorized`, on by default): a subzone
  outside any category keeps its own lists and takes the zone's for the kinds it lacks (retail or
  Forever).
- "Subzones also play zone music" (`/rm zonemusic`, off by default): the same for every subzone,
  including those in a category.

With both off, it plays only its own, as in the game. A subzone's own list of a kind still replaces
the zone's list of that kind.

Retail's tracks play from the game's `_forever_\sound\music` folder, not from the addon's, so
the addon needs that folder in place. Restart the game after adding files to it: `/reload`
doesn't find new files.

## Getting the music (for players)

Download `RetailMusicSetup.exe` from the [Releases page](https://github.com/b5635/WoW-Forever-Retail-Music-Addon/releases)
and run it. There's nothing to install. It needs Windows 10 (May 2019 update or later) or Windows 11.

1. **Find WoW Forever.** It looks in the registry, Battle.net's settings, the running game and the
   usual folders. Browse accepts the World of Warcraft folder, `_forever_`, or any folder inside it.
2. **Choose your music.** World of Warcraft and Warcraft III music are both ticked. Each shows how much
   is already downloaded and how much is left, with the free space on the drive.
3. **Download.** Three files at a time, with progress, speed, time left, and Pause. Failed files can be
   tried again. If many fail in a row it stops and suggests checking the connection.
4. **Install the addon.** If it's missing or older than the newest release, setup downloads and installs
   it. A copy in a wrongly named folder, like `AddOns\RetailMusic-master`, can be moved aside.
5. **Done.** Fully restart the game: `/reload` doesn't find new music files.

Things worth knowing:

- Only the music the addon plays is downloaded (about 4 GB), not all of retail's music.
- **"Windows protected your PC"**: the exe isn't signed. Click **More info**, then **Run anyway**.
- **Program Files**: if Windows won't let setup save files there, it says so and offers
  **Restart as administrator**.
- Running it again skips files already downloaded with the right size, and fetches only what's new
  or broken. Closing it mid-download loses nothing.
- WoW music comes from wago.tools, Warcraft III music from KHInsider. Setup writes only to the game's
  `sound\music` and `Interface\AddOns` folders. Its log and remembered folder are in
  `%LOCALAPPDATA%\RetailMusicSetup`.

## Reporting music that doesn't play

The addon quietly records each zone or subzone name it has no entry for, once per combination, with
its map ID and instance ID. `/rm unknown` lists them; `/rm unknown clear` empties the list. After
`/reload` or logout the full list is in `WTF\Account\<account>\SavedVariables\RetailMusic.lua`,
under `unknown`. Send that file for diagnosis. A listed subzone isn't necessarily wrong: one with
no music of its own has no entry and plays its zone's.

## Setup and install

Copy `.env.example` to `.env` (it's not committed) and set the paths for your machine:

| Setting | What it is |
|---|---|
| `RM_MUSIC_DIR` | The game's `sound\music` folder, which the Python tools and `tools\serve_walkthrough.py` read |
| `RM_ADDON_DIR` | Where `tools\deploy.bat` installs the addon |

- `tools\deploy.bat` copies the addon's files to `RM_ADDON_DIR`, overwriting them and deleting
  nothing. Then `/reload`, or restart the game if the addon is new there. Under Program Files it
  may need to run as administrator.
- `tools\package.bat` builds `dist\RetailMusic-<version>.zip` for CurseForge, with the version from
  `RetailMusic.toc`. The zip holds only the addon, not the music, so players need the music in
  their own `sound\music` folder.
- Every push to `master` on GitHub builds that zip and publishes it on the repository's Releases
  page (`.github\workflows\release.yml`). The release's version is the build time in UTC, such as
  `2026.11.29.153045`, so there's no version to bump. It ships the committed `Data\Data.lua` without rebuilding it, so
  run `tools\mapping.bat` before committing a mapping change. Upload the zip to CurseForge by hand.
  The release also carries `RetailMusicSetup.exe`.

### The setup wizard

The wizard's source is in `setup\`, in C# for .NET Framework 4.8, so the exe runs without installing
anything. `tools\build_setup.bat` builds `dist\RetailMusicSetup.exe` and needs the .NET SDK.

- **Its music list** is `setup\manifest.tsv`: each file in `Data\Data.lua`'s track list, with its size
  and source (`wago:<file ID>` or a URL). `tools\mapping.bat` writes it with `tools\build_manifest.py`,
  taking the sizes from your `music\` folder, so commit it with `Data\Data.lua`.
- **Sources:** Warcraft III links are in `mapping\wc3_sources.csv`. A new non-WoW track needs a row there,
  or the build warns that it has no source.
- **Updates without a new exe:** at startup the wizard reads the newest `setup/manifest.tsv` from `master`
  on GitHub. If that fails, it uses the copy built into the exe.
- **Downloads:** WoW files come from wago.tools, trying the newest retail builds and then Forever's.
  wago.tools answers a file missing from a build with an empty reply, so the wizard moves on to the next
  build. A file counts as done when its size matches the list. A valid file of a different size is
  kept and remembered.
- **Test switches**, for checking a change without clicking through:
  - `--test report.txt [--test-dir <empty folder> --test-count 5] [--test-addon-zip <url>]` runs without a
    window. It reports detection, the list, missing files and the addon, and can do a real sample
    download and addon install.
  - `--screenshots <folder>` saves a picture of each page. Add `--test-dir` to include a real download.
- `tools\make_setup_icon.py` draws `setup\setup.ico`.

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
greyed out, and logged when the shuffle rolls them. The Zones tab has Dungeons, Raids, Capitals, Battlegrounds and
Zones tabs, set in `mapping\place_types.csv`; each shows how many places match the search. The place list shows each place's unique
ticked tracks (Tracks) and the same including its subzones and their categories (With subzones), whatever the preview
toggles are set to; click a column heading to sort by it, and again to reverse. Pick a category to list only its subzones;
the subzone list shows each one's category in brackets. The Categories tab lists a category's
tracks and the subzones using it, and plays from it alone.

Each track shows how it got there, under Mapped: `Retail` is Blizzard's own table for that place,
`AI` is a pick made for this addon, and `Forever` is the game's own. The Why column says why, or
`N/A` if no reason was recorded; scroll across for a long one.

Untick a track to stop it playing. "Unticking applies to" says what for: the zone, the subzone or
the category. A category track is unticked for every subzone using that category, so it can only
be ticked or unticked in the Categories tab. A subzone without music of its own shows its zone's
tracks, so unticking one of those is for the whole zone.

The Subzone list has a "Same as zone" column, with a box for each subzone that has exactly its zone's
Forever tracks. Ticked, the subzone plays its zone's retail, AI and Forever tracks, plus its category.
Its track boxes are grayed out, because those tracks belong to the zone: tick them there. Any additions
of its own stop playing but stay recorded, and come back if you untick it. It saves to
`mapping\same_as_zone.csv` and rebuilds at once; `/reload` in game to hear it.

A `=` in that column instead of a box means the subzone has no music or category of its own, so it
already plays its zone's tracks and there's nothing to tick. A blank means it plays something different.

It saves to `mapping\unchecked.csv` and rebuilds `Data\Data.lua` at once; `/reload` in game to hear
it. Unticking a Forever track does nothing where the addon stays out, as the game then plays it.

## Changing the mapping

Edit these, run `tools\mapping.bat`, then `/reload`:

- `mapping\suggestions.csv`: theme picks for music retail doesn't place in vanilla zones. A
  `file:` pattern picks files in `sound\music` directly, such as the Warcraft 3 tracks in `sound\music\warcraft3`.
  On a subzone with no music of its own, those tracks add to its zone's music instead of replacing it.
- `mapping\categories.csv`: groups of subzones with the same Forever tracks, and retail music for each, as whole retail sets (`retail_set`) or specific tracks (`file`).
- `mapping\aliases.csv`: places that also count as having a Forever set their area row doesn't name, such as
  Orgrimmar and `Zone-Orgrimmar`. The set's tracks join the place's Forever list, and retail or suggested copies of
  the same tunes drop out. The tester's Why column shows the row's note.
- `mapping\overrides.csv`: music to leave out, such as sets that sound post-Cataclysm, and
  subzones to keep out of a category.
- `mapping\unchecked.csv`: tracks unticked in the tester, for one place or category.
- `mapping\same_as_zone.csv`: subzones ticked "Same as zone" in the tester.

To go through a whole expansion, ask Claude to walk it (the `walk-expansion` skill), or run
`python tools\walkthrough.py next legion`. Each stop is a retail zone or instance, and it writes
`.walkthrough\legion.html`, a page you open in your browser to play that stop's tracks. Decisions are kept in
`mapping\walkthrough.csv`, so you can stop and resume. Zone stops are grouped by the retail places that play
each set, and every set lists those zones and subzones. Dungeons and raids, and which expansion a set belongs to,
still come from set names, so those can be rough.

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
