**The zip has NO music in it.** The addon won't do anything until the music is in your game folder. There are two ways to get it.

### Easy way: RetailMusicSetup.exe

1. Download `RetailMusicSetup.exe` below and run it. If Windows says "Windows protected your PC", click **More info**, then **Run anyway**.
2. It finds WoW Forever, downloads the music (about 4 GB) and installs or updates the addon.
3. Restart the game completely. `/reload` isn't enough the first time.

Got the addon from WowUp or the zip? Still run setup once for the music.

### Manual way: get the music yourself

Follow [Getting the music without setup](https://github.com/b5635/WoW-Forever-Retail-Music-Addon#getting-the-music-without-setup) in the README. In short:

- The music goes in `World of Warcraft\_forever_\sound\music`, in the folders the README lists.
- WoW tracks come from Blizzard's servers through [wow.export](https://github.com/Kruithne/wow.export). If you have retail installed, you can just dump its whole `sound\music` folder in there.
- The Warcraft III tracks come from KHInsider, and the README has the file names to save them as.
- Then unzip `RetailMusic-<version>.zip` into `_forever_\Interface\AddOns` and restart the game.

### Updating

Run setup again, or redo the manual steps for anything new. New music needs a full game restart. If only the addon changed, `/reload` is enough.
