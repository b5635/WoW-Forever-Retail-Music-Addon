using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace RetailMusicSetup
{
    class AddonStatus
    {
        public string Installed;          // version in the installed RetailMusic.toc, or null
        public List<string> Misplaced = new List<string>(); // AddOns folders holding a copy WoW won't load
        public string Latest;             // newest release's version, or null
        public string ZipUrl;
        public string OnlineProblem;      // why the newest release couldn't be found

        public bool UpdateAvailable => Latest != null && (Installed == null || Addon.Compare(Latest, Installed) > 0);
    }

    static class Addon
    {
        public static string TocVersion(string toc)
        {
            try
            {
                foreach (var line in File.ReadAllLines(toc))
                    if (line.StartsWith("## Version:")) return line.Substring(11).Trim();
                return "unknown";
            }
            catch { return null; }
        }

        /// <summary>Compares dotted versions number by number: 2026.11.29.153045 is newer than 0.1.0.</summary>
        public static int Compare(string a, string b)
        {
            long[] Parts(string v) => v.TrimStart('v', 'V').Split('.', '-')
                .Select(p => long.TryParse(new string(p.TakeWhile(char.IsDigit).ToArray()), out var n) ? n : 0).ToArray();
            var x = Parts(a); var y = Parts(b);
            for (int i = 0; i < Math.Max(x.Length, y.Length); i++)
            {
                long p = i < x.Length ? x[i] : 0, q = i < y.Length ? y[i] : 0;
                if (p != q) return p.CompareTo(q);
            }
            return 0;
        }

        public static async Task<AddonStatus> CheckAsync(Game game)
        {
            var s = new AddonStatus();
            var toc = Path.Combine(game.Addon, "RetailMusic.toc");
            if (File.Exists(toc)) s.Installed = TocVersion(toc);

            // A common mistake: unzipping into a folder named after the zip, like RetailMusic-master.
            try
            {
                if (Directory.Exists(game.AddOns))
                    foreach (var dir in Directory.GetDirectories(game.AddOns))
                    {
                        if (Path.GetFileName(dir).Equals("RetailMusic", StringComparison.OrdinalIgnoreCase)) continue;
                        if (File.Exists(Path.Combine(dir, "RetailMusic.toc"))) s.Misplaced.Add(dir);
                    }
            }
            catch (Exception e) { Log.Write("Checking AddOns: " + e.Message); }

            try
            {
                using (var cts = new CancellationTokenSource(TimeSpan.FromSeconds(20)))
                using (var req = new HttpRequestMessage(HttpMethod.Get, Links.LatestRelease))
                {
                    req.Headers.Accept.ParseAdd("application/vnd.github+json");
                    using (var resp = await Net.Client.SendAsync(req, cts.Token))
                    {
                        if ((int)resp.StatusCode == 404) s.OnlineProblem = "there's no release of the addon on GitHub yet";
                        else if (!resp.IsSuccessStatusCode) s.OnlineProblem = "GitHub answered HTTP " + (int)resp.StatusCode;
                        else
                        {
                            var json = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(await resp.Content.ReadAsStringAsync());
                            s.Latest = (json["tag_name"] as string)?.TrimStart('v', 'V');
                            // JavaScriptSerializer gives arrays as ArrayList inside a Dictionary<string, object>.
                            if (json.TryGetValue("assets", out var a) && a is System.Collections.IEnumerable assets && !(a is string))
                                foreach (var asset in assets.OfType<Dictionary<string, object>>())
                                    if (asset["browser_download_url"] is string u && u.EndsWith(".zip", StringComparison.OrdinalIgnoreCase))
                                    { s.ZipUrl = u; break; }
                            if (s.ZipUrl == null) { s.OnlineProblem = "the newest release has no zip"; s.Latest = null; }
                        }
                    }
                }
            }
            catch (Exception e) { s.OnlineProblem = "couldn't reach GitHub (" + e.Message + ")"; }
            Log.Write($"Addon: installed {s.Installed ?? "no"}, newest {s.Latest ?? "unknown"}, misplaced {s.Misplaced.Count}" +
                      (s.OnlineProblem != null ? ", " + s.OnlineProblem : ""));
            return s;
        }

        /// <summary>
        /// Downloads the release zip and copies the addon into AddOns\RetailMusic over any older copy.
        /// Settings are kept: WoW stores them under WTF, not in the addon's folder.
        /// </summary>
        public static async Task InstallAsync(Game game, AddonStatus s)
        {
            var temp = Path.Combine(Path.GetTempPath(), "RetailMusicSetup-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(temp);
            try
            {
                var zip = Path.Combine(temp, "addon.zip");
                using (var cts = new CancellationTokenSource(TimeSpan.FromMinutes(5)))
                using (var resp = await Net.Client.GetAsync(s.ZipUrl, HttpCompletionOption.ResponseHeadersRead, cts.Token))
                {
                    resp.EnsureSuccessStatusCode();
                    using (var f = File.Create(zip)) await resp.Content.CopyToAsync(f);
                }
                var unpacked = Path.Combine(temp, "unpacked");
                ZipFile.ExtractToDirectory(zip, unpacked);
                var toc = Directory.GetFiles(unpacked, "RetailMusic.toc", SearchOption.AllDirectories)
                    .OrderBy(p => p.Length).FirstOrDefault()
                    ?? throw new InvalidDataException("the download doesn't contain the addon");
                var source = Path.GetDirectoryName(toc);
                foreach (var file in Directory.GetFiles(source, "*", SearchOption.AllDirectories))
                {
                    var dest = Path.Combine(game.Addon, file.Substring(source.Length + 1));
                    Directory.CreateDirectory(Path.GetDirectoryName(dest));
                    File.Copy(file, dest, true);
                }
                Log.Write("Installed the addon " + s.Latest + " to " + game.Addon);
            }
            finally
            {
                try { Directory.Delete(temp, true); } catch { }
            }
        }

        /// <summary>Moves a misplaced copy out of AddOns so WoW doesn't load the addon twice. Nothing is deleted.</summary>
        public static string MoveAside(Game game, string dir)
        {
            var parent = Path.GetDirectoryName(game.AddOns); // Interface
            var dest = Path.Combine(parent, "RetailMusic-old-copies", Path.GetFileName(dir));
            for (int i = 2; Directory.Exists(dest); i++)
                dest = Path.Combine(parent, "RetailMusic-old-copies", Path.GetFileName(dir) + " (" + i + ")");
            Directory.CreateDirectory(Path.GetDirectoryName(dest));
            Directory.Move(dir, dest);
            Log.Write("Moved " + dir + " to " + dest);
            return dest;
        }
    }
}
