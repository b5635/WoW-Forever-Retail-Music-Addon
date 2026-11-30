using System;
using System.Collections.Generic;
using System.IO;
using System.Net.Http;
using System.Text;

namespace RetailMusicSetup
{
    /// <summary>Where things live online. Change these in one place.</summary>
    static class Links
    {
        public const string Repo = "b5635/WoW-Forever-Retail-Music-Addon";
        public const string RepoPage = "https://github.com/" + Repo;
        public const string ReleasesPage = RepoPage + "/releases";
        public const string LatestRelease = "https://api.github.com/repos/" + Repo + "/releases/latest";
        public const string RemoteManifest = "https://raw.githubusercontent.com/" + Repo + "/master/setup/manifest.tsv";
        public const string WagoBuilds = "https://wago.tools/api/builds";
        public const string WagoFile = "https://wago.tools/api/casc/{0}?version={1}&download";
        public const string KhinsiderReferer = "https://downloads.khinsider.com/";
    }

    /// <summary>The wizard's own folder in %LOCALAPPDATA%: log, remembered settings, sizes.</summary>
    static class AppData
    {
        public static readonly string Folder = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RetailMusicSetup");
        public static string LogFile => Path.Combine(Folder, "setup.log");
        static string SettingsFile => Path.Combine(Folder, "settings.txt");

        public static string Get(string key)
        {
            try
            {
                foreach (var line in File.ReadAllLines(SettingsFile))
                {
                    int i = line.IndexOf('=');
                    if (i > 0 && line.Substring(0, i) == key) return line.Substring(i + 1);
                }
            }
            catch { }
            return null;
        }

        public static void Set(string key, string value)
        {
            try
            {
                Directory.CreateDirectory(Folder);
                var lines = new List<string>();
                if (File.Exists(SettingsFile))
                    foreach (var line in File.ReadAllLines(SettingsFile))
                        if (!line.StartsWith(key + "=")) lines.Add(line);
                lines.Add(key + "=" + value);
                File.WriteAllLines(SettingsFile, lines);
            }
            catch (Exception e) { Log.Write("Couldn't save settings: " + e.Message); }
        }
    }

    static class Log
    {
        static readonly object Gate = new object();

        public static void Write(string message)
        {
            lock (Gate)
            {
                try
                {
                    Directory.CreateDirectory(AppData.Folder);
                    File.AppendAllText(AppData.LogFile,
                        DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  " + message + Environment.NewLine,
                        Encoding.UTF8);
                }
                catch { }
            }
        }
    }

    static class Net
    {
        public static readonly HttpClient Client = Create();

        static HttpClient Create()
        {
            var handler = new HttpClientHandler
            {
                AutomaticDecompression = System.Net.DecompressionMethods.GZip | System.Net.DecompressionMethods.Deflate,
            };
            var client = new HttpClient(handler) { Timeout = System.Threading.Timeout.InfiniteTimeSpan };
            client.DefaultRequestHeaders.UserAgent.ParseAdd("RetailMusicSetup/" + Version);
            return client;
        }

        public static string Version =>
            typeof(Net).Assembly.GetName().Version.ToString(3);
    }

    static class Fmt
    {
        public static string Size(long bytes)
        {
            if (bytes < 1024 * 1024) return Math.Max(0, bytes / 1024) + " KB";
            if (bytes < 1024L * 1024 * 1024) return (bytes / 1048576.0).ToString("0") + " MB";
            return (bytes / 1073741824.0).ToString("0.0") + " GB";
        }

        public static string Count(int n) => n.ToString("#,0");

        public static string Duration(double seconds)
        {
            if (double.IsNaN(seconds) || double.IsInfinity(seconds) || seconds < 0) return "";
            if (seconds < 60) return "less than a minute";
            if (seconds < 3600) { int m = (int)Math.Ceiling(seconds / 60); return m + (m == 1 ? " minute" : " minutes"); }
            int h = (int)(seconds / 3600), mm = (int)Math.Round((seconds - h * 3600) / 60);
            return h + (h == 1 ? " hour" : " hours") + (mm > 0 ? " " + mm + " min" : "");
        }

        public static string Plural(int n, string one, string many) => Count(n) + " " + (n == 1 ? one : many);
    }

    /// <summary>The folders inside WoW Forever's _forever_ folder that the wizard writes to.</summary>
    class Game
    {
        public readonly string Folder;
        public Game(string folder) { Folder = folder; }
        public string Music => Path.Combine(Folder, "sound", "music");
        public string AddOns => Path.Combine(Folder, "Interface", "AddOns");
        public string Addon => Path.Combine(AddOns, "RetailMusic");
        public string MusicFile(string relative) => Path.Combine(Music, relative.Replace('/', '\\'));
    }
}
