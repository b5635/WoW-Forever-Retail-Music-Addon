using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace RetailMusicSetup
{
    class WizardForm : Form
    {
        // ---- look ----------------------------------------------------------------------------
        static readonly Color Accent = Color.FromArgb(0, 95, 184);
        static readonly Color Ok = Color.FromArgb(16, 124, 16);
        static readonly Color Warn = Color.FromArgb(150, 90, 0);
        static readonly Color Bad = Color.FromArgb(196, 43, 28);
        static readonly Color Muted = Color.FromArgb(96, 96, 96);
        static readonly Color FooterBack = Color.FromArgb(243, 243, 243);
        static readonly Color NoticeBack = Color.FromArgb(255, 244, 206);
        enum Kind { Ok, Warn, Bad, Busy, Info }

        readonly float scale;
        int S(int px) => (int)Math.Round(px * scale);

        // ---- state ---------------------------------------------------------------------------
        readonly Options opts;
        Game game;
        readonly Task<(List<Track> tracks, string source)> listTask;
        List<Track> missingWow = new List<Track>(), missingWc3 = new List<Track>();
        int totalWow, totalWc3;
        List<Track> toDownload = new List<Track>();
        Downloader dl;
        CancellationTokenSource dlStop;
        bool downloading, closingQuietly;
        AddonStatus addon;
        int downloadedThisRun;

        // ---- frame ---------------------------------------------------------------------------
        readonly Label title = new Label(), subtitle = new Label(), stepLabel = new Label();
        readonly Panel body = new Panel();
        Panel footer;
        readonly Button back = new Button(), next = new Button(), cancel = new Button();

        class Page
        {
            public string Title, Subtitle, NextText = "Next  >";
            public bool CanBack = true, ShowCancel = true;
            public FlowLayoutPanel Panel;
            public Func<Task> Enter;
            public Func<Task<int>> Next;   // page to go to, or -1 to stay
        }
        readonly List<Page> pages = new List<Page>();
        int index = -1;

        const int Welcome = 0, Folder = 1, Choose = 2, Download = 3, AddonPage = 4, Done = 5;

        public WizardForm(Options opts)
        {
            this.opts = opts;
            using (var g = CreateGraphics()) scale = g.DpiX / 96f;
            listTask = Manifest.LoadAsync();
            if (opts.Shots != null && opts.TestDir != null)
            {
                // Testing: a short list, so the screenshots can include a real download.
                var full = listTask;
                listTask = Task.Run(async () =>
                {
                    var (all, source) = await full;
                    var few = all.Where(t => !t.IsWarcraft3).Take(opts.TestCount).Concat(all.Where(t => t.IsWarcraft3).Take(2)).ToList();
                    return (few, source);
                });
            }

            Text = "RetailMusic Setup";
            Font = new Font("Segoe UI", 9.75f);
            AutoScaleMode = AutoScaleMode.None;
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(S(720), S(520));
            BackColor = Color.White;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

            BuildFrame();
            pages.Add(WelcomePage());
            pages.Add(FolderPage());
            pages.Add(ChoosePage());
            pages.Add(DownloadPage());
            pages.Add(AddonPageBuild());
            pages.Add(DonePage());

            Shown += async (s, e) =>
            {
                if (opts.Shots != null) { await TakeScreenshots(); return; }
                await GoTo(opts.Resume && opts.Game != null ? Folder : Welcome);
                if (opts.Resume && opts.Game != null) OnNext();
            };
            FormClosing += OnClosing;
        }

        // ---- frame and navigation ------------------------------------------------------------
        void BuildFrame()
        {
            var header = new Panel { Dock = DockStyle.Top, Height = S(76), BackColor = Color.White };
            var stripe = new Panel { Dock = DockStyle.Left, Width = S(6), BackColor = Accent };
            title.SetBounds(S(26), S(13), S(660), S(30));
            title.Font = new Font("Segoe UI Semibold", 14f);
            title.ForeColor = Color.FromArgb(32, 32, 32);
            subtitle.SetBounds(S(27), S(44), S(660), S(22));
            subtitle.ForeColor = Muted;
            header.Controls.AddRange(new Control[] { title, subtitle, stripe });
            var headerLine = new Panel { Dock = DockStyle.Top, Height = 1, BackColor = Color.FromArgb(222, 222, 222) };

            footer = new Panel { Dock = DockStyle.Bottom, Height = S(58), BackColor = FooterBack };
            var footerLine = new Panel { Dock = DockStyle.Bottom, Height = 1, BackColor = Color.FromArgb(222, 222, 222) };
            stepLabel.AutoSize = true;
            stepLabel.ForeColor = Muted;
            stepLabel.Location = new Point(S(24), S(20));
            foreach (var b in new[] { back, next, cancel })
            {
                b.AutoSize = true;
                b.MinimumSize = new Size(S(100), S(32));
                b.Padding = new Padding(S(6), 0, S(6), 0);
                b.UseVisualStyleBackColor = true;
            }
            back.Text = "<  Back";
            cancel.Text = "Cancel";
            next.Font = new Font(Font, FontStyle.Bold);
            var buttons = new FlowLayoutPanel
            {
                FlowDirection = FlowDirection.RightToLeft, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, WrapContents = false,
                Anchor = AnchorStyles.Right | AnchorStyles.Top, BackColor = FooterBack,
            };
            buttons.Controls.AddRange(new Control[] { cancel, next, back });
            footer.Controls.Add(stepLabel);
            footer.Controls.Add(buttons);
            footer.Layout += (s, e) =>
            {
                var size = buttons.GetPreferredSize(Size.Empty);
                buttons.Location = new Point(footer.ClientSize.Width - size.Width - S(16), Math.Max(0, (footer.ClientSize.Height - size.Height) / 2));
                stepLabel.Location = new Point(S(24), (footer.ClientSize.Height - stepLabel.Height) / 2);
            };

            back.Click += async (s, e) => { if (index > 0) await GoTo(index == Choose ? Folder : index == AddonPage ? Choose : index - 1); };
            next.Click += (s, e) => OnNext();
            cancel.Click += (s, e) => Close();
            AcceptButton = next;

            body.Dock = DockStyle.Fill;
            body.Padding = new Padding(S(30), S(20), S(30), S(8));
            body.BackColor = Color.White;
            Controls.Add(body);
            Controls.Add(headerLine);
            Controls.Add(header);
            Controls.Add(footerLine);
            Controls.Add(footer);
        }

        async Task GoTo(int i)
        {
            index = i;
            var p = pages[i];
            body.SuspendLayout();
            body.Controls.Clear();
            body.Controls.Add(p.Panel);
            body.ResumeLayout();
            title.Text = p.Title;
            subtitle.Text = p.Subtitle;
            stepLabel.Text = i == Welcome ? "" : "Step " + Math.Min(i, 4) + " of 4";
            next.Text = p.NextText;
            back.Enabled = p.CanBack && i > 0;
            back.Visible = i > 0 && i != Done;
            cancel.Visible = p.ShowCancel;
            footer.PerformLayout();
            next.Enabled = true;
            if (p.Enter != null)
            {
                try { await p.Enter(); }
                catch (Exception e) { Log.Write("Page " + i + ": " + e); MessageBox.Show(this, e.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error); }
            }
        }

        bool busyNext;
        async void OnNext()
        {
            if (busyNext || !next.Enabled) return;
            busyNext = true;
            var p = pages[index];
            bool backWas = back.Enabled;
            next.Enabled = false; back.Enabled = false;
            int to = index + 1;
            try { if (p.Next != null) to = await p.Next(); }
            catch (Exception e)
            {
                Log.Write("Next on page " + index + ": " + e);
                MessageBox.Show(this, e.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
                to = -1;
            }
            busyNext = false;
            if (to < 0) { if (pages[index] == p) { next.Enabled = true; back.Enabled = backWas; } return; }
            if (to >= pages.Count) { closingQuietly = true; Close(); return; }
            await GoTo(to);
        }

        void OnClosing(object sender, FormClosingEventArgs e)
        {
            if (closingQuietly || index == Done || opts.Shots != null) return;
            if (downloading)
            {
                var r = MessageBox.Show(this,
                    "Stop downloading?\n\nEverything downloaded so far is kept. Run setup again any time and it carries on from here.",
                    Text, MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2);
                if (r != DialogResult.Yes) { e.Cancel = true; return; }
                dlStop?.Cancel();
                return;
            }
            if (index > Welcome &&
                MessageBox.Show(this, "Quit setup?\n\nYou can run it again any time.", Text,
                    MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) != DialogResult.Yes)
                e.Cancel = true;
        }

        // ---- building blocks -------------------------------------------------------------------
        FlowLayoutPanel NewPanel()
        {
            var p = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, WrapContents = false,
                AutoScroll = true, BackColor = Color.White,
            };
            // Wrap every text label to the page's width.
            p.Layout += (s, e) =>
            {
                int w = p.ClientSize.Width - S(6);
                foreach (Control c in p.Controls) FitWidth(c, w);
            };
            return p;
        }

        void FitWidth(Control c, int w)
        {
            int inner = w - c.Margin.Horizontal;
            if (c is Label l && l.AutoSize) l.MaximumSize = new Size(Math.Max(50, inner), 0);
            else if (c is ProgressBar) c.Width = inner;
            else if (c is Panel box && box.Tag as string == "notice")
            {
                box.Width = inner;
                foreach (Control k in box.Controls) FitWidth(k, inner - box.Padding.Horizontal);
            }
        }

        Label Para(string text, float size = 9.75f, FontStyle style = FontStyle.Regular, Color? color = null, int top = 0, int left = 0)
        {
            return new Label
            {
                AutoSize = true, Text = text, Font = new Font("Segoe UI", size, style),
                ForeColor = color ?? Color.FromArgb(32, 32, 32), Margin = new Padding(S(left), S(top), 0, S(6)),
                UseMnemonic = false,
            };
        }

        void SetStatus(Label l, Kind kind, string text)
        {
            string mark = kind == Kind.Ok ? "\u2714  " : kind == Kind.Warn ? "\u26A0  " : kind == Kind.Bad ? "\u2716  " : kind == Kind.Busy ? "\u2026  " : "";
            l.ForeColor = kind == Kind.Ok ? Ok : kind == Kind.Warn ? Warn : kind == Kind.Bad ? Bad : kind == Kind.Busy ? Muted : Color.FromArgb(32, 32, 32);
            l.Text = mark + text;
            l.Visible = text.Length > 0;
        }

        Panel Notice(string heading, string text, out Label textLabel)
        {
            var box = new Panel
            {
                Tag = "notice", BackColor = NoticeBack, Padding = new Padding(S(14), S(10), S(14), S(10)),
                Margin = new Padding(0, S(10), 0, S(8)),
            };
            var h = Para(heading, 10f, FontStyle.Bold, Color.FromArgb(90, 60, 0));
            h.Margin = new Padding(0);
            var t = Para(text, 9.75f, FontStyle.Regular, Color.FromArgb(70, 50, 0));
            t.Margin = new Padding(0, S(4), 0, 0);
            box.Controls.Add(h);
            box.Controls.Add(t);
            textLabel = t;
            box.Layout += (s, e) =>
            {
                h.Location = new Point(box.Padding.Left, box.Padding.Top);
                t.Location = new Point(box.Padding.Left, h.Bottom + S(4));
                box.Height = t.Bottom + box.Padding.Bottom;
            };
            return box;
        }

        Button SmallButton(string text)
        {
            return new Button
            {
                Text = text, AutoSize = true, MinimumSize = new Size(S(90), S(30)), Padding = new Padding(S(6), 0, S(6), 0),
                UseVisualStyleBackColor = true, Margin = new Padding(0, S(4), S(8), S(6)),
            };
        }

        LinkLabel Link(string text, Action click, int top = 0)
        {
            var l = new LinkLabel { Text = text, AutoSize = true, Margin = new Padding(0, S(top), 0, S(6)), LinkColor = Accent };
            l.LinkClicked += (s, e) => click();
            return l;
        }

        static void Open(string target)
        {
            try { Process.Start(new ProcessStartInfo(target) { UseShellExecute = true }); }
            catch (Exception e) { Log.Write("Open " + target + ": " + e.Message); }
        }

        // ---- 0: welcome ------------------------------------------------------------------------
        Page WelcomePage()
        {
            var p = new Page { Title = "Welcome to RetailMusic Setup", Subtitle = "Downloads RetailMusic's music and installs the addon.", Panel = NewPanel() };
            var embedded = Manifest.Embedded();
            p.Panel.Controls.Add(Para(
                "RetailMusic adds music from the newer World of Warcraft expansions, and from Warcraft III, to WoW Forever, " +
                "alongside the game's own. The music isn't part of the addon, so this wizard downloads it into your game folder.", top: 4));
            p.Panel.Controls.Add(Para("Here's what happens:", 10f, FontStyle.Bold, top: 10));
            p.Panel.Controls.Add(Para(
                "1.   Find your WoW Forever folder\n" +
                "2.   Choose the music (about " + Fmt.Size(embedded.Sum(t => t.Size)) + ")\n" +
                "3.   Download it\n" +
                "4.   Install or update the RetailMusic addon", left: 8));
            p.Panel.Controls.Add(Para(
                "You can stop at any time. Run setup again later and it carries on where it left off, skipping music you already have.",
                top: 10));
            p.Panel.Controls.Add(Para(
                "World of Warcraft music comes from wago.tools and Warcraft III music from KHInsider. Setup only adds files to your " +
                "game's sound\\music and Interface\\AddOns folders. Nothing else on your PC is changed, and nothing is installed.",
                9f, color: Muted, top: 10));
            return p;
        }

        // ---- 1: game folder --------------------------------------------------------------------
        TextBox folderBox;
        Label folderStatus, adminText, runningNote;
        Button adminButton;
        FlowLayoutPanel adminRow;

        Page FolderPage()
        {
            var p = new Page { Title = "Find WoW Forever", Subtitle = "Where is the game installed?", Panel = NewPanel() };
            p.Panel.Controls.Add(Para(
                "Setup looks for WoW Forever on this PC by itself. Check the folder below, or click Browse to choose it. " +
                "You can pick the World of Warcraft folder or the _forever_ folder inside it.", top: 4));

            var row = new FlowLayoutPanel { AutoSize = true, WrapContents = false, Margin = new Padding(0, S(10), 0, S(4)) };
            folderBox = new TextBox { Width = S(530), Margin = new Padding(0, S(5), S(8), 0) };
            var browse = SmallButton("Browse...");
            browse.Margin = new Padding(0, S(3), 0, 0);
            row.Controls.Add(folderBox);
            row.Controls.Add(browse);
            p.Panel.Controls.Add(row);
            p.Panel.Layout += (s, e) => folderBox.Width = Math.Max(S(200), p.Panel.ClientSize.Width - browse.Width - S(20));

            folderStatus = Para("", top: 6);
            p.Panel.Controls.Add(folderStatus);

            adminRow = new FlowLayoutPanel { AutoSize = true, FlowDirection = FlowDirection.TopDown, WrapContents = false, Visible = false, Margin = new Padding(0) };
            adminText = Para("");
            adminButton = SmallButton("Restart as administrator");
            try { adminButton.Image = SystemIcons.Shield.ToBitmap().GetThumbnailImage(S(16), S(16), null, IntPtr.Zero); adminButton.TextImageRelation = TextImageRelation.ImageBeforeText; } catch { }
            adminRow.Controls.Add(adminButton);
            p.Panel.Controls.Add(adminRow);

            runningNote = Para("", 9f, top: 10);
            p.Panel.Controls.Add(runningNote);

            bool searched = false;
            folderBox.TextChanged += (s, e) =>
            {
                adminRow.Visible = false;
                if (folderBox.Text.Trim().Length == 0) { SetStatus(folderStatus, Kind.Info, ""); return; }
                var f = GameFinder.Normalize(folderBox.Text);
                if (f != null) SetStatus(folderStatus, Kind.Ok, "This is WoW Forever.");
                else SetStatus(folderStatus, Kind.Bad,
                    "WoW Forever isn't in this folder. Choose the World of Warcraft folder, or the _forever_ folder inside it.");
            };
            browse.Click += (s, e) =>
            {
                using (var d = new FolderBrowserDialog
                {
                    Description = "Choose the World of Warcraft folder, or the _forever_ folder inside it.",
                    ShowNewFolderButton = false,
                })
                {
                    try { if (Directory.Exists(folderBox.Text)) d.SelectedPath = folderBox.Text; } catch { }
                    if (d.ShowDialog(this) != DialogResult.OK) return;
                    var f = GameFinder.Normalize(d.SelectedPath);
                    folderBox.Text = f ?? d.SelectedPath;
                }
            };
            adminButton.Click += (s, e) => RestartAsAdmin();

            p.Enter = async () =>
            {
                SetStatus(runningNote, Kind.Warn, GameFinder.GameRunning()
                    ? "WoW is running. That's fine, but you'll need to close it fully and start it again afterwards to hear the new music."
                    : "");
                if (searched || folderBox.Text.Length > 0) return;
                searched = true;
                if (opts.Game != null) { folderBox.Text = opts.Game; return; }
                SetStatus(folderStatus, Kind.Busy, "Looking for WoW Forever...");
                next.Enabled = false;
                var found = await Task.Run(() => GameFinder.Find());
                next.Enabled = true;
                if (found.Count == 0)
                {
                    SetStatus(folderStatus, Kind.Warn,
                        "Setup couldn't find WoW Forever by itself. Click Browse and choose the World of Warcraft folder.");
                    return;
                }
                folderBox.Text = found[0];
                SetStatus(folderStatus, Kind.Ok, "Found WoW Forever." +
                    (found.Count > 1 ? " There's more than one copy on this PC: click Browse to choose another." : ""));
            };

            p.Next = async () =>
            {
                var f = GameFinder.Normalize(folderBox.Text);
                if (f == null)
                {
                    SetStatus(folderStatus, Kind.Bad,
                        folderBox.Text.Trim().Length == 0
                            ? "Choose the folder WoW Forever is installed in first: click Browse."
                            : "WoW Forever isn't in this folder. Choose the World of Warcraft folder, or the _forever_ folder inside it.");
                    return -1;
                }
                folderBox.Text = f;
                var g = new Game(f);
                SetStatus(folderStatus, Kind.Busy, "Checking that setup can save files there...");
                var problem = await Task.Run(() => GameFinder.WriteProblem(g));
                if (problem != null)
                {
                    if (GameFinder.IsAdmin())
                        SetStatus(folderStatus, Kind.Bad,
                            "Windows won't let setup save files in " + problem + ", even as administrator. " +
                            "Check that the folder isn't read-only, and that your antivirus isn't blocking it " +
                            "(Windows Security calls this \"Controlled folder access\").");
                    else
                    {
                        SetStatus(folderStatus, Kind.Bad,
                            "Windows won't let setup save files in " + problem + ". This is normal when the game is in Program Files. " +
                            "Click \"Restart as administrator\" below, then choose Yes when Windows asks.");
                        adminRow.Visible = true;
                        adminButton.Focus();
                    }
                    return -1;
                }
                game = g;
                AppData.Set("game", f);
                SetStatus(folderStatus, Kind.Ok, "This is WoW Forever.");
                return Choose;
            };
            return p;
        }

        void RestartAsAdmin()
        {
            var f = GameFinder.Normalize(folderBox.Text) ?? folderBox.Text;
            try
            {
                Process.Start(new ProcessStartInfo(Application.ExecutablePath, "--resume --game \"" + f.TrimEnd('\\') + "\"")
                {
                    UseShellExecute = true, Verb = "runas",
                });
                Log.Write("Restarting as administrator");
                closingQuietly = true;
                Close();
            }
            catch (Win32Exception e) when (e.NativeErrorCode == 1223)
            {
                SetStatus(folderStatus, Kind.Bad,
                    "Windows didn't give setup permission. Click \"Restart as administrator\" again and choose Yes, " +
                    "or choose a WoW folder outside Program Files.");
            }
        }

        // ---- 2: choose music -------------------------------------------------------------------
        CheckBox wowBox, wc3Box;
        Label wowCount, wc3Count, chooseStatus, chooseTotal, chooseSpace;

        Page ChoosePage()
        {
            var p = new Page { Title = "Choose your music", Subtitle = "We recommend keeping both ticked.", Panel = NewPanel(), NextText = "Download" };
            chooseStatus = Para("", top: 2);
            p.Panel.Controls.Add(chooseStatus);

            CheckBox Box(string text) => new CheckBox
            {
                Text = text, Checked = true, AutoSize = true, Font = new Font("Segoe UI Semibold", 10.5f),
                Margin = new Padding(0, S(12), 0, 0),
            };
            wowBox = Box("World of Warcraft music");
            p.Panel.Controls.Add(wowBox);
            p.Panel.Controls.Add(Para("Zone music from The Burning Crusade to the newest expansion, played in Forever's zones and towns.", 9f, color: Muted, left: 22));
            wowCount = Para("", left: 22);
            p.Panel.Controls.Add(wowCount);

            wc3Box = Box("Warcraft III music");
            p.Panel.Controls.Add(wc3Box);
            p.Panel.Controls.Add(Para("Tracks from Reign of Chaos and The Frozen Throne, played in zones that suit them, like orc tracks in orc towns.", 9f, color: Muted, left: 22));
            wc3Count = Para("", left: 22);
            p.Panel.Controls.Add(wc3Count);

            chooseTotal = Para("", 10f, FontStyle.Bold, top: 16);
            p.Panel.Controls.Add(chooseTotal);
            chooseSpace = Para("", 9f, color: Muted);
            p.Panel.Controls.Add(chooseSpace);

            wowBox.CheckedChanged += (s, e) => UpdateTotals();
            wc3Box.CheckedChanged += (s, e) => UpdateTotals();

            p.Enter = async () =>
            {
                next.Enabled = false;
                wowBox.Enabled = wc3Box.Enabled = false;
                SetStatus(chooseStatus, Kind.Busy, "Checking which music you already have...");
                chooseTotal.Text = chooseSpace.Text = wowCount.Text = wc3Count.Text = "";
                var (tracks, _) = await listTask;
                var g = game;
                var missing = await Task.Run(() => Scanner.Missing(g, tracks));
                totalWow = tracks.Count(t => !t.IsWarcraft3);
                totalWc3 = tracks.Count - totalWow;
                missingWow = missing.Where(t => !t.IsWarcraft3).ToList();
                missingWc3 = missing.Where(t => t.IsWarcraft3).ToList();
                ShowCount(wowCount, totalWow, missingWow);
                ShowCount(wc3Count, totalWc3, missingWc3);
                SetStatus(chooseStatus, missing.Count == 0 ? Kind.Ok : Kind.Info,
                    missing.Count == 0 ? "You already have all the music. Nothing to download." : "");
                wowBox.Enabled = wc3Box.Enabled = true;
                next.Enabled = true;
                UpdateTotals();
            };

            p.Next = async () =>
            {
                await Task.Yield();
                toDownload = (wowBox.Checked ? missingWow : new List<Track>()).Concat(wc3Box.Checked ? missingWc3 : new List<Track>()).ToList();
                if (toDownload.Count == 0) return AddonPage;
                long need = toDownload.Sum(t => t.Size);
                long free = FreeSpace();
                if (free >= 0 && free < need + 200L * 1024 * 1024)
                {
                    MessageBox.Show(this,
                        "There isn't enough free space on " + DriveName() + ".\n\nThe music needs " + Fmt.Size(need) +
                        " and there's " + Fmt.Size(free) + " free. Free up some space, then click Download again.",
                        Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return -1;
                }
                return Download;
            };
            return p;
        }

        void ShowCount(Label l, int total, List<Track> missing)
        {
            int have = total - missing.Count;
            if (missing.Count == 0) SetStatus(l, Kind.Ok, "All " + Fmt.Count(total) + " files already downloaded");
            else SetStatus(l, Kind.Info, Fmt.Count(have) + " of " + Fmt.Count(total) + " files downloaded  \u00B7  " +
                                         Fmt.Plural(missing.Count, "file", "files") + " to go (" + Fmt.Size(missing.Sum(t => t.Size)) + ")");
        }

        void UpdateTotals()
        {
            var sel = (wowBox.Checked ? missingWow : new List<Track>()).Concat(wc3Box.Checked ? missingWc3 : new List<Track>()).ToList();
            long need = sel.Sum(t => t.Size), free = FreeSpace();
            if (sel.Count == 0)
            {
                chooseTotal.Text = missingWow.Count + missingWc3.Count == 0 ? "" : "Nothing ticked: no music will be downloaded.";
                next.Text = "Next  >";
            }
            else
            {
                chooseTotal.Text = "To download: " + Fmt.Plural(sel.Count, "file", "files") + ", " + Fmt.Size(need) +
                                   "  \u00B7  roughly " + Fmt.Duration(need / (4.0 * 1024 * 1024)) + " on a typical connection";
                next.Text = "Download";
            }
            if (free < 0) { chooseSpace.Text = ""; return; }
            bool enough = free >= need + 200L * 1024 * 1024;
            chooseSpace.ForeColor = enough ? Muted : Bad;
            chooseSpace.Text = (enough ? "" : "\u2716  Not enough space. ") + "Free space on drive " + DriveName() + " " + Fmt.Size(free);
        }

        long FreeSpace()
        {
            try { return new DriveInfo(Path.GetPathRoot(game.Folder)).AvailableFreeSpace; } catch { return -1; }
        }

        string DriveName()
        {
            try { return Path.GetPathRoot(game.Folder).TrimEnd('\\'); } catch { return "the drive"; }
        }

        // ---- 3: download -----------------------------------------------------------------------
        ProgressBar bar;
        Label dlHeadline, dlCounts, dlSpeed, dlNow, dlResult;
        Button pauseButton, retryButton;
        LinkLabel logLink;
        readonly System.Windows.Forms.Timer tick = new System.Windows.Forms.Timer { Interval = 300 };
        readonly Queue<(DateTime when, long bytes)> samples = new Queue<(DateTime, long)>();

        Page DownloadPage()
        {
            var p = new Page { Title = "Downloading music", Subtitle = "You can keep using your PC. Leave this window open until it finishes.", Panel = NewPanel(), CanBack = false };
            dlHeadline = Para("Starting...", 11f, FontStyle.Bold, top: 6);
            p.Panel.Controls.Add(dlHeadline);
            bar = new ProgressBar { Height = S(22), Maximum = 1000, Margin = new Padding(0, S(6), 0, S(8)) };
            p.Panel.Controls.Add(bar);
            dlCounts = Para("");
            p.Panel.Controls.Add(dlCounts);
            dlSpeed = Para("", color: Muted);
            p.Panel.Controls.Add(dlSpeed);
            dlNow = Para("", 9f, color: Muted);
            dlNow.AutoEllipsis = true;
            p.Panel.Controls.Add(dlNow);

            var buttons = new FlowLayoutPanel { AutoSize = true, WrapContents = false, Margin = new Padding(0, S(8), 0, 0) };
            pauseButton = SmallButton("Pause");
            retryButton = SmallButton("Try again");
            retryButton.Visible = false;
            buttons.Controls.Add(pauseButton);
            buttons.Controls.Add(retryButton);
            p.Panel.Controls.Add(buttons);

            dlResult = Para("", top: 8);
            dlResult.Visible = false;
            p.Panel.Controls.Add(dlResult);
            logLink = Link("Show the details (log file)", () => Open(AppData.LogFile));
            logLink.Visible = false;
            p.Panel.Controls.Add(logLink);

            pauseButton.Click += (s, e) =>
            {
                if (dl == null) return;
                dl.Paused = !dl.Paused;
                pauseButton.Text = dl.Paused ? "Resume" : "Pause";
                samples.Clear();
            };
            // Everything asked for that still isn't there: the failed files, and any not reached
            // if setup stopped early.
            retryButton.Click += async (s, e) => await RunDownload(Scanner.Missing(game, toDownload));
            tick.Tick += (s, e) => UpdateProgress();

            p.Enter = () => RunDownload(toDownload);
            return p;
        }

        async Task RunDownload(List<Track> list)
        {
            dl = new Downloader(game);
            dlStop = new CancellationTokenSource();
            downloading = true;
            next.Enabled = false;
            retryButton.Visible = false;
            dlResult.Visible = false;
            logLink.Visible = false;
            pauseButton.Visible = true;
            pauseButton.Text = "Pause";
            dl.Paused = false;
            samples.Clear();
            dlHeadline.Text = "Downloading...";
            dlHeadline.ForeColor = Color.FromArgb(32, 32, 32);
            tick.Start();
            var token = dlStop.Token;
            try { await dl.RunAsync(list, token); }
            finally { downloading = false; tick.Stop(); }
            if (token.IsCancellationRequested) return; // the window is closing
            downloadedThisRun += dl.Done;
            UpdateProgress();
            pauseButton.Visible = false;
            dlSpeed.Text = dlNow.Text = "";
            next.Enabled = true;
            next.Focus();
            if (dl.FailedCount == 0)
            {
                bar.Value = bar.Maximum;
                dlHeadline.ForeColor = Ok;
                dlHeadline.Text = "\u2714  Download complete";
                dlCounts.Text = Fmt.Plural(dl.Done, "file", "files") + " downloaded, " + Fmt.Size(dl.BytesDone) + ". Click Next to finish.";
                return;
            }
            dlHeadline.ForeColor = Warn;
            int left = dl.Total - dl.Done;
            if (dl.GaveUp)
            {
                dlHeadline.Text = "\u26A0  Downloading stopped";
                SetStatus(dlResult, Kind.Info,
                    "Lots of files failed one after another, so setup stopped. Usually your internet connection dropped, " +
                    "or the download site is busy. Check your connection, then click \"Try again\". " +
                    Fmt.Plural(left, "file is", "files are") + " still to download; nothing you already have is lost.");
            }
            else
            {
                dlHeadline.Text = "\u26A0  Almost done: " + Fmt.Plural(dl.FailedCount, "file", "files") + " couldn't be downloaded";
                SetStatus(dlResult, Kind.Info,
                    "Click \"Try again\": that usually fixes it. Or click Next to carry on without " +
                    (dl.FailedCount == 1 ? "it" : "them") + ". The addon plays everything else, and running setup again later " +
                    "fetches whatever is missing.\n\nMissing: " +
                    string.Join(", ", dl.Failed.Take(5).Select(f => f.track.Name)) + (dl.FailedCount > 5 ? ", ..." : ""));
            }
            retryButton.Visible = true;
            logLink.Visible = true;
            dlResult.Visible = true;
        }

        void UpdateProgress()
        {
            if (dl == null) return;
            long done = Math.Min(dl.BytesDone, dl.BytesTotal);
            bar.Value = dl.BytesTotal == 0 ? 0 : (int)(bar.Maximum * (double)done / dl.BytesTotal);
            dlCounts.Text = Fmt.Count(dl.Done) + " of " + Fmt.Count(dl.Total) + " files  \u00B7  " +
                            Fmt.Size(done) + " of " + Fmt.Size(dl.BytesTotal) +
                            (dl.FailedCount > 0 ? "  \u00B7  " + Fmt.Count(dl.FailedCount) + " failed" : "");
            if (!downloading) return;
            if (dl.Paused) { dlSpeed.Text = "Paused. Click Resume to carry on."; dlNow.Text = ""; return; }
            var now = DateTime.UtcNow;
            samples.Enqueue((now, dl.BytesDone));
            while (samples.Count > 2 && (now - samples.Peek().when).TotalSeconds > 10) samples.Dequeue();
            var first = samples.Peek();
            double secs = (now - first.when).TotalSeconds;
            if (secs >= 2)
            {
                double rate = (dl.BytesDone - first.bytes) / secs;
                dlSpeed.Text = rate <= 0 ? "Waiting for the server..." :
                    Fmt.Size((long)rate) + "/s  \u00B7  about " + Fmt.Duration((dl.BytesTotal - done) / rate) + " left";
            }
            var names = dl.Current.Keys.Take(3).ToList();
            dlNow.Text = names.Count == 0 ? "" : "Now: " + string.Join(",  ", names);
        }

        // ---- 4: addon --------------------------------------------------------------------------
        Label addonStatus, misplacedText;
        CheckBox installBox, moveBox;
        LinkLabel releasesLink;

        Page AddonPageBuild()
        {
            var p = new Page { Title = "The RetailMusic addon", Subtitle = "The addon is what plays the music in game.", Panel = NewPanel() };
            addonStatus = Para("", top: 4);
            p.Panel.Controls.Add(addonStatus);
            installBox = new CheckBox { AutoSize = true, Checked = true, Visible = false, Font = new Font("Segoe UI Semibold", 10f), Margin = new Padding(0, S(10), 0, S(4)) };
            p.Panel.Controls.Add(installBox);
            releasesLink = Link("Open the addon's download page", () => Open(Links.ReleasesPage), 4);
            releasesLink.Visible = false;
            p.Panel.Controls.Add(releasesLink);
            misplacedText = Para("", top: 14);
            p.Panel.Controls.Add(misplacedText);
            moveBox = new CheckBox { AutoSize = true, Checked = true, Visible = false, Text = "Move it out of the AddOns folder for me (nothing is deleted)", Margin = new Padding(0, S(2), 0, S(4)) };
            p.Panel.Controls.Add(moveBox);
            installBox.CheckedChanged += (s, e) => next.Text = installBox.Visible && installBox.Checked ? "Install" : "Next  >";

            p.Enter = async () =>
            {
                next.Enabled = false;
                installBox.Visible = releasesLink.Visible = moveBox.Visible = false;
                SetStatus(misplacedText, Kind.Info, "");
                SetStatus(addonStatus, Kind.Busy, "Checking the addon...");
                addon = await Addon.CheckAsync(game);
                next.Enabled = true;
                ShowAddon();
            };

            p.Next = async () =>
            {
                if (installBox.Visible && installBox.Checked)
                {
                    SetStatus(addonStatus, Kind.Busy, "Downloading and installing the addon...");
                    try { await Addon.InstallAsync(game, addon); }
                    catch (Exception e)
                    {
                        Log.Write("Install failed: " + e);
                        SetStatus(addonStatus, Kind.Bad, "Couldn't install the addon: " + e.Message +
                            "\nClick Install to try again, or get it from the download page.");
                        releasesLink.Visible = true;
                        return -1;
                    }
                }
                if (moveBox.Visible && moveBox.Checked && File.Exists(Path.Combine(game.Addon, "RetailMusic.toc")))
                    foreach (var dir in addon.Misplaced)
                    {
                        try { Addon.MoveAside(game, dir); }
                        catch (Exception e)
                        {
                            Log.Write("Move " + dir + ": " + e);
                            MessageBox.Show(this, "Couldn't move " + dir + ":\n" + e.Message + "\n\nClose WoW if it's running, or move that folder yourself.",
                                Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        }
                    }
                return Done;
            };
            return p;
        }

        void ShowAddon()
        {
            var a = addon;
            if (a.Installed != null && !a.UpdateAvailable)
            {
                SetStatus(addonStatus, Kind.Ok, "RetailMusic is installed (version " + a.Installed + ")." + (a.Latest == null ? "" : " It's up to date."));
                if (a.Latest == null)
                {
                    SetStatus(misplacedText, Kind.Info, "Setup couldn't check for a newer version: " + a.OnlineProblem + ".");
                    misplacedText.ForeColor = Muted;
                }
            }
            else if (a.Installed != null)
            {
                SetStatus(addonStatus, Kind.Info, "RetailMusic is installed (version " + a.Installed + "). A newer version is available: " + a.Latest + ".");
                installBox.Text = "Update it to version " + a.Latest;
                installBox.Visible = true;
            }
            else if (a.Latest != null)
            {
                SetStatus(addonStatus, Kind.Warn, "The RetailMusic addon isn't installed yet. You need it for the music to play.");
                installBox.Text = "Download and install it for me (version " + a.Latest + ")";
                installBox.Visible = true;
            }
            else
            {
                SetStatus(addonStatus, Kind.Bad, "The RetailMusic addon isn't installed, and setup couldn't download it: " + a.OnlineProblem +
                    ".\nGet it from CurseForge or from the download page below, and unzip it into:\n" + game.AddOns);
                releasesLink.Visible = true;
            }
            installBox.Checked = true;
            next.Text = installBox.Visible ? "Install" : "Next  >";

            if (a.Misplaced.Count > 0)
            {
                SetStatus(misplacedText, Kind.Warn,
                    "There's also a copy of RetailMusic in " + string.Join(", ", a.Misplaced.Select(d => "AddOns\\" + Path.GetFileName(d))) +
                    ". WoW only loads it from a folder named exactly RetailMusic, and two copies can clash.");
                moveBox.Visible = a.Installed != null || installBox.Visible;
            }
        }

        // ---- 5: done ---------------------------------------------------------------------------
        Label doneMusic, doneAddon;
        Panel restartBox;

        Page DonePage()
        {
            var p = new Page { Title = "All set!", Subtitle = "RetailMusic is ready.", Panel = NewPanel(), NextText = "Finish", CanBack = false, ShowCancel = false };
            doneMusic = Para("", 10f, top: 4);
            doneAddon = Para("", 10f);
            p.Panel.Controls.Add(doneMusic);
            p.Panel.Controls.Add(doneAddon);
            restartBox = Notice("Fully restart WoW",
                "If the game is open, close it completely and start it again. Typing /reload isn't enough: WoW only finds new music files when it starts.",
                out _);
            p.Panel.Controls.Add(restartBox);
            p.Panel.Controls.Add(Para("In game, type /rm to open RetailMusic's options.", top: 4));
            var openMusic = Link("Open the music folder", () => Open(game.Music), 6);
            p.Panel.Controls.Add(openMusic);
            p.Panel.Controls.Add(Para("Run setup again after updating the addon: it fetches any newly added music, and skips what you have.", 9f, color: Muted, top: 8));

            p.Enter = async () =>
            {
                var (tracks, _) = await listTask;
                var g = game;
                var missing = await Task.Run(() => Scanner.Missing(g, tracks));
                int wowLeft = missing.Count(t => !t.IsWarcraft3), wc3Left = missing.Count - wowLeft;
                if (missing.Count == 0)
                    SetStatus(doneMusic, Kind.Ok, "Music: all " + Fmt.Count(tracks.Count) + " files are in your game folder.");
                else
                {
                    var parts = new List<string>();
                    if (wowLeft > 0) parts.Add(Fmt.Plural(wowLeft, "World of Warcraft file", "World of Warcraft files"));
                    if (wc3Left > 0) parts.Add(Fmt.Plural(wc3Left, "Warcraft III file", "Warcraft III files"));
                    SetStatus(doneMusic, Kind.Warn, "Music: " + string.Join(" and ", parts) + " not downloaded. " +
                        "The addon plays what you have. Run setup again to get the rest.");
                }
                var toc = Path.Combine(game.Addon, "RetailMusic.toc");
                if (File.Exists(toc)) SetStatus(doneAddon, Kind.Ok, "Addon: RetailMusic " + Addon.TocVersion(toc) + " is installed.");
                else SetStatus(doneAddon, Kind.Warn, "Addon: not installed yet. Get it from CurseForge or " + Links.ReleasesPage + ".");
                restartBox.Visible = true;
            };
            return p;
        }

        // ---- screenshots, for checking the layout without clicking through -----------------------
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern bool PrintWindow(IntPtr hwnd, IntPtr hdc, uint flags);

        async Task TakeScreenshots()
        {
            Directory.CreateDirectory(opts.Shots);
            void Shot(string name)
            {
                Refresh();
                Application.DoEvents();
                Activate();
                // Let Windows paint and finish the progress bar's fill animation.
                for (var until = DateTime.Now.AddMilliseconds(1200); DateTime.Now < until;) { Application.DoEvents(); Thread.Sleep(20); }
                using (var bmp = new Bitmap(Width, Height))
                {
                    // PrintWindow captures the window even when another one covers it, and unlike
                    // DrawToBitmap it draws progress bars.
                    using (var g = Graphics.FromImage(bmp))
                    {
                        var hdc = g.GetHdc();
                        try { PrintWindow(Handle, hdc, 2); } finally { g.ReleaseHdc(hdc); }
                    }
                    bmp.Save(Path.Combine(opts.Shots, name + ".png"), ImageFormat.Png);
                }
            }
            try
            {
                await GoTo(Welcome); Shot("1-welcome");
                await GoTo(Folder); Shot("2-folder");
                SetStatus(folderStatus, Kind.Bad,
                    "Windows won't let setup save files in C:\\Program Files (x86)\\World of Warcraft\\_forever_\\sound\\music. This is normal when the game is in Program Files. " +
                    "Click \"Restart as administrator\" below, then choose Yes when Windows asks.");
                adminRow.Visible = true; Shot("2b-folder-no-access");
                adminRow.Visible = false;
                game = new Game(opts.TestDir ?? GameFinder.Normalize(folderBox.Text) ?? folderBox.Text);
                await GoTo(Choose); Shot("3-choose");
                if (opts.TestDir != null)
                {
                    // A real download through the page, with the short list.
                    var to = await pages[Choose].Next();
                    if (to == Download) { await GoTo(Download); Shot("4-download-real"); }
                }
                // Show the download page with made-up progress instead of downloading.
                index = Download;
                body.Controls.Clear(); body.Controls.Add(pages[Download].Panel);
                title.Text = pages[Download].Title; subtitle.Text = pages[Download].Subtitle;
                stepLabel.Text = "Step 3 of 4"; back.Enabled = false; next.Enabled = false;
                bar.Value = 420; dlHeadline.Text = "Downloading...";
                dlCounts.Text = "876 of 2,086 files  \u00B7  1.8 GB of 4.3 GB";
                dlSpeed.Text = "5 MB/s  \u00B7  about 9 minutes left";
                dlNow.Text = "Now: mus_110_hallowfall_h.mp3,  mus_80_stormsong_b.mp3,  mus_52_zandalari_2_b_02.mp3";
                Shot("4-download");
                await GoTo(AddonPage); Shot("5-addon");
                await GoTo(Done); Shot("6-done");
            }
            catch (Exception e) { Log.Write("Screenshots: " + e); }
            closingQuietly = true;
            Close();
        }
    }
}
