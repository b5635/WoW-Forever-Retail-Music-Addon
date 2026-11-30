using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace RetailMusicSetup
{
    /// <summary>Finds WoW Forever's _forever_ folder and checks it can be written to.</summary>
    static class GameFinder
    {
        /// <summary>True for a WoW Forever game folder: .flavor.info says wowf, or it's _forever_ with Wow.exe.</summary>
        public static bool IsForever(string dir)
        {
            try
            {
                if (string.IsNullOrEmpty(dir) || !Directory.Exists(dir)) return false;
                var flavor = Path.Combine(dir, ".flavor.info");
                if (File.Exists(flavor))
                    return File.ReadAllLines(flavor).Any(l => l.Trim().Equals("wowf", StringComparison.OrdinalIgnoreCase));
                return Path.GetFileName(dir.TrimEnd('\\', '/')).Equals("_forever_", StringComparison.OrdinalIgnoreCase)
                    && File.Exists(Path.Combine(dir, "Wow.exe"));
            }
            catch { return false; }
        }

        /// <summary>
        /// Turns whatever folder the player picked into the _forever_ folder: the World of Warcraft folder,
        /// _forever_ itself, a folder inside it (Interface, sound...) or Wow.exe. Null if none of these.
        /// </summary>
        public static string Normalize(string path)
        {
            if (string.IsNullOrWhiteSpace(path)) return null;
            try
            {
                path = Environment.ExpandEnvironmentVariables(path.Trim().Trim('"'));
                if (File.Exists(path)) path = Path.GetDirectoryName(path);
                var dir = new DirectoryInfo(path);
                for (int up = 0; dir != null && up < 4; up++, dir = dir.Parent)
                {
                    if (!dir.Exists) continue;
                    if (IsForever(dir.FullName)) return dir.FullName.TrimEnd('\\');
                    var named = Path.Combine(dir.FullName, "_forever_");
                    if (IsForever(named)) return named;
                    if (up == 0)
                        foreach (var child in SafeDirs(dir.FullName))
                            if (IsForever(child)) return child.TrimEnd('\\');
                }
            }
            catch (Exception e) { Log.Write("Normalize " + path + ": " + e.Message); }
            return null;
        }

        static IEnumerable<string> SafeDirs(string dir)
        {
            try { return Directory.GetDirectories(dir); } catch { return new string[0]; }
        }

        /// <summary>Every WoW Forever folder found on this PC, most likely first.</summary>
        public static List<string> Find()
        {
            var found = new List<string>();
            void Try(string candidate, string from)
            {
                var f = Normalize(candidate);
                if (f != null && !found.Any(x => x.Equals(f, StringComparison.OrdinalIgnoreCase)))
                {
                    found.Add(f);
                    Log.Write("Found WoW Forever at " + f + " (from " + from + ")");
                }
            }

            var remembered = AppData.Get("game");
            if (remembered != null) Try(remembered, "last time");

            foreach (var (path, from) in RegistryPaths()) Try(path, from);
            foreach (var path in BattleNetPaths()) Try(path, "Battle.net");
            foreach (var path in RunningGame()) Try(path, "the running game");
            foreach (var path in CommonPaths()) Try(path, "a usual folder");
            return found;
        }

        static IEnumerable<(string, string)> RegistryPaths()
        {
            var results = new List<(string, string)>();
            foreach (var hive in new[] { RegistryHive.LocalMachine, RegistryHive.CurrentUser })
                foreach (var view in new[] { RegistryView.Registry32, RegistryView.Registry64 })
                {
                    try
                    {
                        using (var root = RegistryKey.OpenBaseKey(hive, view))
                        {
                            using (var wow = root.OpenSubKey(@"SOFTWARE\Blizzard Entertainment\World of Warcraft"))
                                if (wow != null)
                                {
                                    AddValues(wow, results, "registry");
                                    foreach (var name in wow.GetSubKeyNames())
                                        using (var sub = wow.OpenSubKey(name))
                                            if (sub != null) AddValues(sub, results, "registry");
                                }
                            using (var un = root.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"))
                                if (un != null)
                                    foreach (var name in un.GetSubKeyNames())
                                        using (var app = un.OpenSubKey(name))
                                        {
                                            var display = app?.GetValue("DisplayName") as string ?? "";
                                            if (display.IndexOf("Warcraft", StringComparison.OrdinalIgnoreCase) < 0) continue;
                                            if (app.GetValue("InstallLocation") is string loc && loc.Length > 0)
                                                results.Add((loc, "Windows' installed programs"));
                                        }
                        }
                    }
                    catch (Exception e) { Log.Write("Registry: " + e.Message); }
                }
            return results;
        }

        static void AddValues(RegistryKey key, List<(string, string)> results, string from)
        {
            foreach (var value in new[] { "InstallPath", "GamePath" })
                if (key.GetValue(value) is string s && s.Length > 0) results.Add((s, from));
        }

        static readonly Regex WindowsPath = new Regex(@"[A-Za-z]:[\\/][^\x00-\x1f""*?<>|]{2,240}");

        /// <summary>Paths in Battle.net's product database and config that mention Warcraft.</summary>
        static IEnumerable<string> BattleNetPaths()
        {
            var results = new List<string>();
            var programData = Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData);
            var roaming = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
            var files = new[]
            {
                Path.Combine(programData, "Battle.net", "Agent", "product.db"),
                Path.Combine(programData, "Battle.net", "Agent", ".product.db"),
                Path.Combine(roaming, "Battle.net", "Battle.net.config"),
            };
            foreach (var file in files)
            {
                try
                {
                    if (!File.Exists(file)) continue;
                    var text = Encoding.UTF8.GetString(File.ReadAllBytes(file)).Replace("\\\\", "\\");
                    foreach (Match m in WindowsPath.Matches(text))
                    {
                        var p = m.Value.TrimEnd();
                        if (p.IndexOf("Warcraft", StringComparison.OrdinalIgnoreCase) >= 0) results.Add(p);
                        else if (file.EndsWith(".config")) results.Add(Path.Combine(p, "World of Warcraft"));
                    }
                }
                catch (Exception e) { Log.Write("Battle.net " + file + ": " + e.Message); }
            }
            return results;
        }

        static IEnumerable<string> RunningGame()
        {
            var results = new List<string>();
            foreach (var p in Process.GetProcessesByName("Wow"))
                try { results.Add(p.MainModule.FileName); } catch { }
            return results;
        }

        static IEnumerable<string> CommonPaths()
        {
            var results = new List<string>();
            foreach (var drive in DriveInfo.GetDrives())
            {
                try { if (drive.DriveType != DriveType.Fixed || !drive.IsReady) continue; } catch { continue; }
                var r = drive.RootDirectory.FullName;
                foreach (var sub in new[]
                {
                    @"Program Files (x86)\World of Warcraft", @"Program Files\World of Warcraft", "World of Warcraft",
                    @"Games\World of Warcraft", @"Blizzard\World of Warcraft", @"Battle.net\World of Warcraft",
                    @"Program Files (x86)\Battle.net\World of Warcraft", @"Games\Blizzard\World of Warcraft",
                })
                    results.Add(Path.Combine(r, sub));
            }
            return results;
        }

        /// <summary>True when WoW is running. Not a problem, but the player must restart it afterwards.</summary>
        public static bool GameRunning()
        {
            try { return Process.GetProcessesByName("Wow").Length > 0; } catch { return false; }
        }

        public static bool IsAdmin()
        {
            try { return new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator); }
            catch { return false; }
        }

        /// <summary>Null if the wizard can create files in the music and AddOns folders, else why not.</summary>
        public static string WriteProblem(Game game)
        {
            foreach (var dir in new[] { game.Music, game.AddOns })
            {
                try
                {
                    Directory.CreateDirectory(dir);
                    var test = Path.Combine(dir, ".retailmusic-write-test");
                    File.WriteAllText(test, "test");
                    File.Delete(test);
                }
                catch (Exception e) when (e is UnauthorizedAccessException || e is IOException || e is System.Security.SecurityException)
                {
                    Log.Write("Can't write to " + dir + ": " + e.Message);
                    return dir;
                }
            }
            return null;
        }
    }
}
