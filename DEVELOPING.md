# Developing Retail Music

Notes for working on the addon, the mapping and the setup wizard. Players want [README.md](README.md).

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
- A push to `master` on GitHub builds that zip and publishes it on the repository's Releases
  page (`.github\workflows\release.yml`), but only if it changes something players get: `Core.lua`,
  `RetailMusic.toc`, `Data\Data.lua`, `media\`, `setup\` (the wizard and its `manifest.tsv`), the
  packaging scripts, `.github\workflows\` or `.github\release_notes.md`. A README-only or tooling-only push doesn't release. To release anyway, run the
  workflow by hand from the Actions tab. The release's version is the build time in UTC, such as
  `2026.11.29.153045`, so there's no version to bump. It ships the committed `Data\Data.lua` without rebuilding it, so
  run `tools\mapping.bat` before committing a mapping change. Upload the zip to CurseForge by hand.
  The release also carries `RetailMusicSetup.exe`. Its notes are `.github\release_notes.md`, with
  GitHub's list of changes added after them, so edit that file to change what every release says.
- [WowUp Hub](https://wowup.io/guide/wowup/hub) picks up each new GitHub release by itself. It needs
  the addon's folder at the top of the zip (it is) and reads the TOCs inside to tell which game a
  release is for, so `copy_addon.bat` also writes `RetailMusic_Forever.toc`, a copy of
  `RetailMusic.toc` under the Hub's WoW Forever name. Edit only `RetailMusic.toc`. The Hub's icon is
  the repo's social preview image, its category comes from the repo's GitHub topics, and
  screenshots go in a `.previews` folder on the released commit.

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

### The zone map site

`docs/` is the [zone map](https://b5635.github.io/WoW-Forever-Retail-Music-Addon/) on GitHub Pages:
every zone and subzone in `Data\Data.lua`, what plays there with the default settings, and the Why
note for each track. `tools\build_site.py` writes `docs\data.js` from `Data.lua`, `TesterInfo.json`,
`setup\manifest.tsv` and `mappings\listfile_music.csv`. It runs at the end of `mapping.bat`.
**Commit `docs\data.js` along with `Data.lua`**: GitHub serves `docs/` on master as it is, with
no build step. Its `resolve` copies `Resolve` in `Core.lua` with the default settings, so change it
along with the other two.

To look at it locally, run `tools\site.bat`: it rebuilds `data.js` and opens the page. `mapping.bat`
rebuilds it too, so after a mapping change just refresh the page.

A suggestion whose note says it was the user's pick ("User's pick after listening" and the like)
shows as Hand-picked instead of AI, with "user" written as "author". One whose set was marked `map`
in `mapping\walkthrough.csv` says which expansion's walkthrough it came from. `build_data.py` puts
those sets and their files in `TesterInfo.json` under `walkthrough`.

Pages is set to "Deploy from a branch", `master`, `/docs` under Settings > Pages. `docs/.nojekyll`
stops GitHub from running Jekyll on it.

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
