using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace RetailMusicSetup
{
    class Options
    {
        public string Game;          // --game <folder>: start with this folder (used after "Restart as administrator")
        public bool Resume;          // --resume: go straight past the folder page
        public string TestOut;       // --test <file>: no window; check detection, the list and the addon, write a report
        public string TestDir;       // --test-dir <folder>: with --test, also download a few files into this fake game folder
        public int TestCount = 5;    // --test-count <n>
        public string Shots;         // --screenshots <folder>: save a picture of every page, then quit
        public string TestZip;       // --test-addon-zip <url>: with --test and --test-dir, install the addon from this zip

        public static Options Parse(string[] args)
        {
            var o = new Options();
            for (int i = 0; i < args.Length; i++)
            {
                string Next() => i + 1 < args.Length ? args[++i] : null;
                switch (args[i].ToLowerInvariant())
                {
                    case "--game": o.Game = Next(); break;
                    case "--resume": o.Resume = true; break;
                    case "--test": o.TestOut = Next(); break;
                    case "--test-dir": o.TestDir = Next(); break;
                    case "--test-count": int.TryParse(Next(), out o.TestCount); break;
                    case "--screenshots": o.Shots = Next(); break;
                    case "--test-addon-zip": o.TestZip = Next(); break;
                }
            }
            return o;
        }
    }

    static class Program
    {
        [STAThread]
        static int Main(string[] args)
        {
            var opts = Options.Parse(args);
            Log.Write("---- RetailMusic Setup " + Net.Version + " started" + (GameFinder.IsAdmin() ? " as administrator" : "") +
                      (args.Length > 0 ? " with " + string.Join(" ", args) : ""));
            if (opts.TestOut != null) return SelfTest.Run(opts).GetAwaiter().GetResult();

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
            Application.ThreadException += (s, e) => Crash(e.Exception);
            AppDomain.CurrentDomain.UnhandledException += (s, e) => Crash(e.ExceptionObject as Exception);
            Application.Run(new WizardForm(opts));
            return 0;
        }

        static void Crash(Exception e)
        {
            Log.Write("Unexpected error: " + e);
            MessageBox.Show(
                "Something unexpected went wrong:\n\n" + e?.Message +
                "\n\nAnything already downloaded is kept. Please run setup again. If it keeps happening, " +
                "share the log file with the addon's author:\n" + AppData.LogFile,
                "RetailMusic Setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    /// <summary>A windowless run for checking the wizard without clicking through it.</summary>
    static class SelfTest
    {
        public static async Task<int> Run(Options o)
        {
            var r = new StringBuilder();
            void Say(string s) { r.AppendLine(s); Log.Write("TEST " + s); }
            int failures = 0;
            try
            {
                var found = GameFinder.Find();
                Say("Found: " + (found.Count == 0 ? "nothing" : string.Join(" | ", found)));
                var (tracks, source) = await Manifest.LoadAsync();
                var wow = tracks.Count(t => !t.IsWarcraft3);
                Say($"Music list ({source}): {tracks.Count} files, {Fmt.Size(tracks.Sum(t => t.Size))}; {wow} WoW, {tracks.Count - wow} Warcraft III");
                Say($"Built-in list: {Manifest.Embedded().Count} files");
                if (found.Count > 0)
                {
                    var game = new Game(found[0]);
                    var missing = Scanner.Missing(game, tracks);
                    Say($"Missing in {game.Music}: {missing.Count} files, {Fmt.Size(missing.Sum(t => t.Size))}");
                    foreach (var t in missing.Take(10)) Say("  missing " + t.Path);
                    Say("Write check: " + (GameFinder.WriteProblem(game) ?? "OK"));
                    var a = await Addon.CheckAsync(game);
                    Say($"Addon: installed {a.Installed ?? "no"}, newest {a.Latest ?? "unknown"}, update {a.UpdateAvailable}, " +
                        $"misplaced {a.Misplaced.Count}, problem {a.OnlineProblem ?? "none"}");
                }
                if (o.TestDir != null && o.TestZip != null)
                {
                    var game = new Game(o.TestDir);
                    for (int round = 1; round <= 2; round++) // twice: a fresh install, then over the top
                    {
                        await Addon.InstallAsync(game, new AddonStatus { ZipUrl = o.TestZip, Latest = "test" });
                        var toc = Path.Combine(game.Addon, "RetailMusic.toc");
                        var files = Directory.GetFiles(game.Addon, "*", SearchOption.AllDirectories).Length;
                        Say($"Addon install {round}: toc {(File.Exists(toc) ? Addon.TocVersion(toc) : "MISSING")}, {files} files");
                        if (!File.Exists(toc) || !File.Exists(Path.Combine(game.Addon, "Data", "Data.lua"))) failures++;
                    }
                    var after = await Addon.CheckAsync(game);
                    Say($"After install: installed {after.Installed}, misplaced {after.Misplaced.Count}");
                }
                if (o.TestDir != null)
                {
                    var game = new Game(o.TestDir);
                    var pick = tracks.Where(t => !t.IsWarcraft3).Take(o.TestCount).Concat(tracks.Where(t => t.IsWarcraft3).Take(2)).ToList();
                    var before = Scanner.Missing(game, pick).Count;
                    var dl = new Downloader(game);
                    var start = DateTime.Now;
                    await dl.RunAsync(Scanner.Missing(game, pick), default);
                    Say($"Test download: {before} missing before, {dl.Done} downloaded, {dl.FailedCount} failed, " +
                        $"{Fmt.Size(dl.BytesDone)} in {(DateTime.Now - start).TotalSeconds:0} s");
                    foreach (var (t, why) in dl.Failed) { Say("  failed " + t.Path + ": " + why); failures++; }
                    foreach (var t in pick)
                    {
                        var f = new FileInfo(game.MusicFile(t.Path));
                        Say($"  {t.Path}: {(f.Exists ? f.Length.ToString() : "absent")} bytes, expected {t.Size}" +
                            (f.Exists && f.Length == t.Size ? " OK" : " MISMATCH"));
                        if (!f.Exists || f.Length != t.Size) failures++;
                    }
                    var after = Scanner.Missing(game, pick).Count;
                    Say($"Missing after: {after}");
                    if (after != 0) failures++;
                    var leftovers = Directory.GetFiles(game.Music, "*.part", SearchOption.AllDirectories).Length;
                    Say($".part files left: {leftovers}");
                    if (leftovers != 0) failures++;
                }
            }
            catch (Exception e) { Say("ERROR " + e); failures++; }
            Say(failures == 0 ? "RESULT OK" : "RESULT FAILURES " + failures);
            File.WriteAllText(o.TestOut, r.ToString());
            return failures == 0 ? 0 : 1;
        }
    }
}
