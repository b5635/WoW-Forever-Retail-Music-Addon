# Retail Music

An addon for WoW Forever that adds modern retail WoW's zone music to the old world. Elwynn,
Orgrimmar, Stranglethorn and the rest keep their Forever music, and retail's tracks for each
place get shuffled in with it. Some places also get hand-picked tracks that fit them, and a few
Warcraft III songs show up where they make sense. Where the addon has nothing to add, the game
plays its own music like normal.

> [!WARNING]
> **The addon does NOT include any music.** The zip is only the list of what plays where. **You have to run `RetailMusicSetup.exe` from the
> [Releases page](https://github.com/b5635/WoW-Forever-Retail-Music-Addon/releases) to download the
> music, or the addon WON'T work.** Without it you'll just hear Forever's normal music, plus
> "can't find a music file" warnings. See [Install](#install) below.

## What you need

- WoW Forever on Windows 10 (May 2019 update or newer) or Windows 11.
- About 4 GB of free space on the drive the game is on, for the music.

The addon on its own is just the list of what plays where. The music files have to be in the
game's folder too, and the setup program below downloads them for you.

## Install

1. Download `RetailMusicSetup.exe` from the
   [Releases page](https://github.com/b5635/WoW-Forever-Retail-Music-Addon/releases). Nothing gets
   installed; you just run it.
2. If Windows says **"Windows protected your PC"**, click **More info**, then **Run anyway**. The exe
   isn't signed, which is why that shows up.
3. **Find WoW Forever.** It usually finds the game by itself. If not, click Browse and pick your
   `World of Warcraft` folder (or `_forever_`, or any folder inside it).
4. **Choose your music.** World of Warcraft and Warcraft III music are both ticked. You'll see how
   much you already have, how much is left, and how much space the drive has free.
5. **Download.** It grabs three files at a time and shows progress, speed and time left. You can
   pause, and retry anything that failed.
6. **Install the addon.** If you don't have it, or yours is older than the newest release, setup
   installs it for you.
7. **Restart the game completely.** Quit and start it again. A `/reload` isn't enough the first
   time, because WoW only notices new music files when it starts.

That's it. Log in, walk around, and type `/rm` to see what's playing.

### Updating

Run `RetailMusicSetup.exe` again. It skips everything you already have and only downloads new or
broken files, then updates the addon if there's a newer one. If it downloaded new music, restart
the game. If only the addon changed, `/reload` is enough.

### Installing the addon by hand

If you'd rather not let setup install the addon, grab the `RetailMusic-<version>.zip` from the
Releases page and unzip it into `World of Warcraft\_forever_\Interface\AddOns`. You should end up
with a folder called `RetailMusic` (not `RetailMusic-master` or similar, or the game won't load
it). You still need the music, so run setup at least once for that.

## In game

Type `/rm` to see where you are and what's playing. Settings are under
**Options > AddOns > Retail Music**, or type `/rm options`. The settings also have a Places page
that lists every dungeon, raid, capital, battleground and zone with music, and how many tracks each
one has.

| Command | What it does |
|---|---|
| `/rm` | Where you are and what's playing |
| `/rm help` | List all the commands |
| `/rm options` | Open the settings |
| `/rm on` / `/rm off` | Turn the addon on or off. Off means only the game's own music plays |
| `/rm next` | Skip to another track |
| `/rm ban` | Never play the current track again |
| `/rm unban` | Allow every banned track again |
| `/rm mix 0-100` | How often a retail track plays instead of a Forever one. Default is 75. 0 means Forever only, 100 means retail only |
| `/rm suggestions on` / `off` | The hand-picked tracks. Off leaves only Blizzard's own retail music |
| `/rm categories on` / `off` | Music shared between subzones that play the same Forever tracks |
| `/rm zonemusic on` / `off` | Whether subzones with their own music also play the zone's. Off by default |
| `/rm uncategorized on` / `off` | Same thing, but only for subzones without a category. On by default |
| `/rm gap auto` or `/rm gap <seconds>` | Silence between tracks. `auto` follows the game's sound settings |
| `/rm announce` | Print each new track in chat |
| `/rm unknown` | Places the addon didn't recognize (see below) |

### How subzones work

A subzone with no music of its own (say, a small farm in Elwynn) plays its zone's music. A subzone
with its own music, like a town or a cave, plays only that by default, same as the base game. If
you'd like more variety, `/rm zonemusic on` mixes the zone's music into every subzone.

## Problems

**No music at all.** Check that music is turned on in the game's sound settings. `/rm` will tell you
if it's off.

**The addon says it can't find a music file.** You added music but didn't fully restart the game.
Quit and start it again.

**The addon doesn't show up in the AddOns list.** Make sure the folder is
`_forever_\Interface\AddOns\RetailMusic`, with `RetailMusic.toc` directly inside it. If setup finds a
copy in a wrongly named folder, it offers to move it out of the way and installs a proper one.

**Setup can't save files** (usually because the game is under Program Files). Setup will say so and
offer **Restart as administrator**.

**Downloads keep failing.** Check your connection and run setup again. It picks up where it left off,
and closing it halfway through doesn't lose anything.

**A place has no music, or the wrong music.** The addon quietly keeps a list of zone and subzone names
it didn't recognize. Type `/rm unknown` to see it. To report it, `/reload` or log out, then send the file
`World of Warcraft\_forever_\WTF\Account\<your account>\SavedVariables\RetailMusic.lua` along with where
you were. Not everything on that list is a bug: small subzones without their own music show up there and
play their zone's music anyway.

You can report problems on the [Issues page](https://github.com/b5635/WoW-Forever-Retail-Music-Addon/issues).

## How it was made

I picked the music by hand. Pretty much every zone, dungeon and subzone got looked at, and I
listened to what plays there before deciding what to add. Claude (the AI) helped by suggesting
tracks that might fit a place, and I kept the ones that sounded right and threw out the rest. Every
hand-picked track has a note on why it's there.

The code was vibe coded too: I described what I wanted and Claude wrote most of it. I tested it
in game and fixed things as they came up. If something's off, open an issue.

## Where the music comes from

WoW tracks are downloaded from [wago.tools](https://wago.tools), and Warcraft III tracks from
KHInsider. Setup only writes to the game's `sound\music` and `Interface\AddOns` folders. Its log and
the game folder it remembers are in `%LOCALAPPDATA%\RetailMusicSetup`.

Only the music the addon actually uses gets downloaded (about 4 GB), not all of retail's music.

## For developers

How the mapping works, the music tester, and building the addon and setup are all in
[DEVELOPING.md](DEVELOPING.md).
