using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace RetailMusicSetup
{
    /// <summary>One music file the addon plays: where it goes and where it comes from.</summary>
    class Track
    {
        public string Path;     // relative to sound/music, with forward slashes
        public long Size;       // bytes, as measured on the machine that built the manifest
        public int FileId;      // wago.tools file ID, or 0
        public string Url;      // direct download, for music that isn't on wago.tools
        public bool IsWarcraft3 => Url != null;
        public string Name => Path.Substring(Path.LastIndexOf('/') + 1);
    }

    static class Manifest
    {
        // Only plain relative paths: a manifest from the internet must not write outside the music folder.
        // Keep in step with SAFE_PATH in tools/build_manifest.py.
        static readonly Regex SafePath = new Regex(@"^[a-z0-9_\-][a-z0-9_\- ]*(/[a-z0-9_\-. '()&,!+]+)+\.(mp3|ogg)$", RegexOptions.IgnoreCase);

        public static List<Track> Parse(string text)
        {
            var tracks = new List<Track>();
            foreach (var raw in text.Split('\n'))
            {
                var line = raw.TrimEnd('\r');
                if (line.Length == 0 || line.StartsWith("#")) continue;
                var cols = line.Split('\t');
                if (cols.Length != 3 || !long.TryParse(cols[1], out var size) || size <= 0) continue;
                var path = cols[0];
                if (!SafePath.IsMatch(path) || path.Contains("..")) continue;
                var t = new Track { Path = path, Size = size };
                if (cols[2].StartsWith("wago:") && int.TryParse(cols[2].Substring(5), out var id)) t.FileId = id;
                else if (cols[2].StartsWith("https://")) t.Url = cols[2];
                else continue;
                tracks.Add(t);
            }
            return tracks;
        }

        public static List<Track> Embedded()
        {
            using (var s = typeof(Manifest).Assembly.GetManifestResourceStream("manifest.tsv"))
            using (var r = new StreamReader(s))
                return Parse(r.ReadToEnd());
        }

        /// <summary>
        /// The newest list on GitHub, so tracks mapped after this exe was built are fetched too.
        /// Falls back to the list built into the exe.
        /// </summary>
        public static async Task<(List<Track> tracks, string source)> LoadAsync()
        {
            try
            {
                using (var cts = new CancellationTokenSource(TimeSpan.FromSeconds(15)))
                using (var resp = await Net.Client.GetAsync(Links.RemoteManifest, cts.Token))
                {
                    if (resp.IsSuccessStatusCode)
                    {
                        var list = Parse(await resp.Content.ReadAsStringAsync());
                        if (list.Count > 0)
                        {
                            Log.Write("Using the music list from GitHub: " + list.Count + " files");
                            return (list, "online");
                        }
                    }
                    Log.Write("Music list on GitHub: HTTP " + (int)resp.StatusCode + "; using the built-in list");
                }
            }
            catch (Exception e) { Log.Write("Music list on GitHub unavailable (" + e.Message + "); using the built-in list"); }
            var embedded = Embedded();
            Log.Write("Using the built-in music list: " + embedded.Count + " files");
            return (embedded, "built-in");
        }
    }

    /// <summary>Which files are already in the music folder.</summary>
    static class Scanner
    {
        static string SizesFile => System.IO.Path.Combine(AppData.Folder, "accepted_sizes.tsv");

        /// <summary>
        /// Files that downloaded fine but at a different size than the list says (Blizzard re-encoded one,
        /// say). Remembered so they aren't fetched again on every run.
        /// </summary>
        static Dictionary<string, long> Accepted()
        {
            var d = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);
            try
            {
                if (File.Exists(SizesFile))
                    foreach (var line in File.ReadAllLines(SizesFile))
                    {
                        var c = line.Split('\t');
                        if (c.Length == 2 && long.TryParse(c[1], out var n)) d[c[0]] = n;
                    }
            }
            catch { }
            return d;
        }

        static readonly object Gate = new object();

        public static void Accept(string fullPath, long size)
        {
            lock (Gate)
            {
                try
                {
                    Directory.CreateDirectory(AppData.Folder);
                    File.AppendAllText(SizesFile, fullPath + "\t" + size + Environment.NewLine);
                }
                catch { }
            }
        }

        public static List<Track> Missing(Game game, IEnumerable<Track> tracks)
        {
            var accepted = Accepted();
            var missing = new List<Track>();
            foreach (var t in tracks)
            {
                var full = game.MusicFile(t.Path);
                long len = -1;
                try { var fi = new FileInfo(full); if (fi.Exists) len = fi.Length; } catch { }
                if (len == t.Size) continue;
                if (len > 0 && accepted.TryGetValue(full, out var ok) && ok == len) continue;
                missing.Add(t);
            }
            return missing;
        }
    }

    class TrackFailed : Exception { public TrackFailed(string m) : base(m) { } }

    /// <summary>Downloads tracks a few at a time, resumably and politely.</summary>
    class Downloader
    {
        const int Workers = 3;                       // files at a time; kind to wago.tools and KHInsider
        static readonly TimeSpan PauseBetween = TimeSpan.FromMilliseconds(150);
        static readonly TimeSpan FileTimeout = TimeSpan.FromMinutes(10);
        const int Attempts = 5;

        readonly Game game;
        List<string> builds;
        string lastGoodBuild;

        public int Total, Done, FailedCount;
        public long BytesTotal, BytesDone;
        public volatile bool Paused;
        public readonly ConcurrentDictionary<string, byte> Current = new ConcurrentDictionary<string, byte>();
        public readonly ConcurrentBag<(Track track, string why)> Failed = new ConcurrentBag<(Track, string)>();

        public Downloader(Game game) { this.game = game; }

        /// <summary>Game versions to ask wago.tools for, newest retail first, then Forever's.</summary>
        async Task<List<string>> BuildsAsync()
        {
            var list = new List<string>();
            try
            {
                using (var cts = new CancellationTokenSource(TimeSpan.FromSeconds(30)))
                using (var resp = await Net.Client.GetAsync(Links.WagoBuilds, cts.Token))
                {
                    resp.EnsureSuccessStatusCode();
                    var json = new JavaScriptSerializer { MaxJsonLength = int.MaxValue }
                        .Deserialize<Dictionary<string, object>>(await resp.Content.ReadAsStringAsync());
                    foreach (var (product, count) in new[] { ("wow", 2), ("wowf", 1), ("wowt", 1), ("wow_beta", 1) })
                        // JavaScriptSerializer gives arrays as ArrayList inside a Dictionary<string, object>.
                        if (json.TryGetValue(product, out var v) && v is System.Collections.IEnumerable arr && !(v is string))
                            foreach (var b in arr.Cast<object>().Take(count))
                                if (b is Dictionary<string, object> d && d.TryGetValue("version", out var ver) && ver is string s)
                                    list.Add(s);
                }
            }
            catch (Exception e) { Log.Write("wago.tools builds unavailable: " + e.Message); }
            // Known-good builds as a last resort, should the builds list be down.
            foreach (var b in new[] { "12.1.5.70961", "1.60.1.71139" })
                if (!list.Contains(b)) list.Add(b);
            Log.Write("Game versions to try: " + string.Join(", ", list));
            return list;
        }

        public async Task RunAsync(List<Track> tracks, CancellationToken ct)
        {
            Total = tracks.Count; Done = 0; FailedCount = 0; BytesDone = 0;
            BytesTotal = tracks.Sum(t => t.Size);
            while (Failed.TryTake(out _)) { }
            if (tracks.Any(t => !t.IsWarcraft3) && builds == null) builds = await BuildsAsync();
            Log.Write($"Downloading {Total} files, {Fmt.Size(BytesTotal)}");
            var queue = new ConcurrentQueue<Track>(tracks);
            streak = 0; GaveUp = false;
            using (var inner = CancellationTokenSource.CreateLinkedTokenSource(ct))
            {
                stopAll = inner;
                var workers = Enumerable.Range(0, Workers).Select(_ => Task.Run(() => Work(queue, inner.Token))).ToArray();
                await Task.WhenAll(workers);
                stopAll = null;
            }
            Log.Write($"Finished: {Done} downloaded, {FailedCount} failed" +
                      (GaveUp ? ", stopped after " + StreakLimit + " failures in a row" : ct.IsCancellationRequested ? ", stopped" : ""));
        }

        // Many failures in a row means the connection or the site is down: stop rather than
        // spend hours retrying every file.
        const int StreakLimit = 8;
        int streak;
        CancellationTokenSource stopAll;
        public bool GaveUp;

        async Task Work(ConcurrentQueue<Track> queue, CancellationToken ct)
        {
            while (!ct.IsCancellationRequested && queue.TryDequeue(out var t))
            {
                try
                {
                    while (Paused) await Task.Delay(250, ct);
                    Current[t.Name] = 0;
                    await DownloadOne(t, ct);
                    Interlocked.Increment(ref Done);
                    Interlocked.Exchange(ref streak, 0);
                    await Task.Delay(PauseBetween, ct);
                }
                catch (OperationCanceledException) when (ct.IsCancellationRequested) { return; }
                catch (Exception e)
                {
                    var why = e is TrackFailed ? e.Message : e.GetType().Name + ": " + e.Message;
                    Failed.Add((t, why));
                    Interlocked.Increment(ref FailedCount);
                    Log.Write("FAILED " + t.Path + " (" + (t.IsWarcraft3 ? t.Url : "file ID " + t.FileId) + "): " + why);
                    if (Interlocked.Increment(ref streak) >= StreakLimit && !GaveUp)
                    {
                        GaveUp = true;
                        try { stopAll?.Cancel(); } catch { }
                    }
                }
                finally { Current.TryRemove(t.Name, out _); }
            }
        }

        async Task DownloadOne(Track t, CancellationToken ct)
        {
            var target = game.MusicFile(t.Path);
            Directory.CreateDirectory(System.IO.Path.GetDirectoryName(target));
            var part = target + ".part";
            long got = 0;
            if (t.IsWarcraft3)
            {
                got = await Fetch(t.Url, Links.KhinsiderReferer, part, ct);
                if (got == 0) throw new TrackFailed("the download link no longer works");
            }
            else
            {
                // Try the build that worked last time first: nearly every file is in it.
                var order = new List<string>();
                if (lastGoodBuild != null) order.Add(lastGoodBuild);
                order.AddRange(builds.Where(b => b != lastGoodBuild));
                foreach (var b in order)
                {
                    got = await Fetch(string.Format(Links.WagoFile, t.FileId, b), null, part, ct);
                    if (got > 0) { lastGoodBuild = b; break; }
                }
                if (got == 0) throw new TrackFailed("not found on wago.tools in any game version");
            }

            if (!LooksLikeAudio(part))
            {
                TryDelete(part);
                throw new TrackFailed("what downloaded isn't an audio file");
            }
            if (got != t.Size)
            {
                Log.Write($"{t.Path}: {got} bytes, the list says {t.Size}. Kept, as it's valid audio.");
                Scanner.Accept(target, got);
            }
            if (File.Exists(target)) File.Delete(target);
            File.Move(part, target);
        }

        /// <summary>
        /// Downloads url to path. Returns the bytes written, or 0 if the server doesn't have the file
        /// (wago.tools answers an unknown file with an empty 200). Retries busy and network errors.
        /// </summary>
        async Task<long> Fetch(string url, string referer, string path, CancellationToken ct)
        {
            for (int attempt = 1; ; attempt++)
            {
                long written = 0;
                bool finished = false;
                TimeSpan? wait = null;
                string problem;
                try
                {
                    using (var cts = CancellationTokenSource.CreateLinkedTokenSource(ct))
                    {
                        cts.CancelAfter(FileTimeout);
                        var req = new HttpRequestMessage(HttpMethod.Get, url);
                        if (referer != null) req.Headers.Referrer = new Uri(referer);
                        using (var resp = await Net.Client.SendAsync(req, HttpCompletionOption.ResponseHeadersRead, cts.Token))
                        {
                            var code = (int)resp.StatusCode;
                            if (code == 404 || code == 410) return 0;
                            if (resp.IsSuccessStatusCode)
                            {
                                using (var src = await resp.Content.ReadAsStreamAsync())
                                using (var dst = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 16, true))
                                {
                                    var buf = new byte[1 << 16];
                                    int n;
                                    while ((n = await src.ReadAsync(buf, 0, buf.Length, cts.Token)) > 0)
                                    {
                                        await dst.WriteAsync(buf, 0, n, cts.Token);
                                        written += n;
                                        Interlocked.Add(ref BytesDone, n);
                                    }
                                }
                                if (written == 0) TryDelete(path);
                                finished = true;
                                return written;
                            }
                            problem = "HTTP " + code;
                            if (code != 429 && code < 500)
                                throw new TrackFailed("the server refused it (" + problem + ")");
                            if (resp.Headers.RetryAfter?.Delta is TimeSpan ra) wait = ra;
                        }
                    }
                }
                catch (OperationCanceledException) when (!ct.IsCancellationRequested) { problem = "timed out"; }
                catch (HttpRequestException e) { problem = e.InnerException?.Message ?? e.Message; }
                catch (IOException e) { problem = e.Message; }
                catch (WebException e) { problem = e.Message; }
                finally { if (!finished && written > 0) Interlocked.Add(ref BytesDone, -written); }
                TryDelete(path);
                if (attempt >= Attempts) throw new TrackFailed("gave up after " + Attempts + " tries (" + problem + ")");
                var delay = wait ?? TimeSpan.FromSeconds(Math.Min(60, 2 << attempt));
                Log.Write($"{url}: {problem}; retrying in {delay.TotalSeconds:0} s");
                await Task.Delay(delay, ct);
            }
        }

        static bool LooksLikeAudio(string path)
        {
            try
            {
                var b = new byte[4];
                using (var f = File.OpenRead(path))
                    if (f.Read(b, 0, 4) < 4) return false;
                if (b[0] == 'I' && b[1] == 'D' && b[2] == '3') return true;               // MP3 with tags
                if (b[0] == 'O' && b[1] == 'g' && b[2] == 'g' && b[3] == 'S') return true; // Ogg
                return b[0] == 0xFF && (b[1] & 0xE0) == 0xE0;                            // MP3 frame
            }
            catch { return false; }
        }

        static void TryDelete(string path) { try { if (File.Exists(path)) File.Delete(path); } catch { } }
    }
}
