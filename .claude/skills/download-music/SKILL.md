---
name: download-music
description: Download audio into the RetailMusic addon's music folder, either WoW tracks by file ID from wago.tools or other game soundtracks from a user-chosen album page. Use whenever the user asks to download, fetch or add a soundtrack, expansion's music or missing Forever tracks, or says "like we did before", even if they name only the game or expansion.
---

# Download music

First work out which route applies. Non-WoW music is not on wago.tools.

## WoW music (retail or Forever)

1. Find missing files by comparing the cached `listfile_music.csv` (`MAPPINGS` in `tools/rm_mapping.py`)
   with `RM_MUSIC_DIR` from `.env` (called `music/` here). The listfile's `sound/music/<rest>` becomes `music/<rest>`.
2. Test one file per build before the full run.
3. Download from `https://wago.tools/api/casc/{fileId}?version={build}&download` with a plain client
   User-Agent such as `RetailMusic-addon-tools`. Get builds from `https://wago.tools/api/builds` and the
   manifest in the cache folder. Forever tracks try the Forever build first, retail tracks the retail build.
4. Write the script in the scratchpad. It should be resumable (skip existing files), write to `.part` and
   rename, check for audio magic bytes (`ID3`, `OggS`, or an MP3 frame sync), retry on 429/5xx with backoff,
   pause between files, and log failures to a file.
5. Run it in the background and report when it's done. Thousands of files take a long time. Retry failures
   against other builds, and report any that stay missing by name and file ID.

## Other soundtracks (Warcraft 3 and the like)

1. Use the album pages and the tracks the user picks. If they haven't named a source, set out the options
   and ask. Mention that a paid game's own files should only be pulled if they own it.
2. KHInsider blocked plain requests to its album pages last time. Read the track links in the built-in
   browser, then download the files directly with a referer of `https://downloads.khinsider.com/`.
3. Take MP3 or OGG, since the addon can't load FLAC.
4. Download to the scratchpad, check with `ffprobe`, then move to `music/<collection>/` with lowercase names
   and a prefix, like `music/warcraft3/wc3_lordaeron_fall.mp3`.
5. Note the album's labels (Orc, Undead, Alliance, Night Elves), since they guide the mapping. Check them
   against any mapping you proposed earlier.

## Finishing

- Spot-check with `ffprobe` and report count, size and failures. Compare lengths with the track list.
- If the request was ambiguous, make the likely choice, put it in its own folder so it's easy to remove, and
  say so. ("War within and war within" was taken as Midnight once.)
- New files don't play until mapped, so offer `map-music`. Run `cmd //c "tools\mapping.bat nopause"` once the
  download has finished, since the build only sees files that exist at that moment.
- Tell the user a **full game restart** is needed, not `/reload`.
- Keep what's downloaded. Don't clean it up unless asked.
