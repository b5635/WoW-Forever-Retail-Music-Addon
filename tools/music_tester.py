"""Plays the addon's music by zone and subzone, outside the game.

Reads Data/Data.lua directly, so it shows what the addon will do after a
tools/mapping.bat, with no /reload. Each place's pool is worked out and shuffled
the way Core.lua does it.

Forever's own tracks live in the game's archives, so only those that also exist
in music/ can be played here. The shuffle still rolls the others, and logs them.

Unticking a track writes it to mapping/unchecked.csv and rebuilds Data.lua, so it survives
every later tools/mapping.bat. Data/TesterInfo.json, which only this window reads, has the
unticked tracks and how each track got mapped.
"""

import csv
import ctypes
import json
import os
import random
import re
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont
from tkinter import messagebox, ttk

import rm_mapping as rm

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "Data" / "Data.lua"
TESTER_INFO = ROOT / "Data" / "TesterInfo.json"
BUILD = ROOT / "tools" / "build_data.py"
MUSIC = rm.MUSIC
LISTFILE = ROOT / "mappings" / "listfile_music.csv"

# The same defaults and constants as Core.lua.
DEFAULT_MIX = 50
DEFAULT_SUGGEST_SHARE = 35
DEFAULT_CATEGORY_SHARE = 30
RECENT = 6
NATIVE_LENGTH = 180
MIN_LENGTH = 10
ATTEMPTS = 8

WHOLE_ZONE = "(whole zone)"
ALL_CATEGORIES = "All categories"
PLACE_TYPES = (("dungeon", "Dungeons"), ("raid", "Raids"), ("capital", "Capitals"), ("battleground", "Battlegrounds"), ("zone", "Zones"))
LENGTH_WARNING = 2  # seconds a file may differ from Data.lua before it's logged
TICK_MS = 250
BUILD_DELAY_MS = 500  # lets a few clicks share one rebuild
WHY_MIN_WIDTH = 300
BROWSE_WIDTH = 380
CELL_PADDING = 16
TICKED = "\u2611"
UNTICKED = "\u2610"
INHERITS = "="  # no box: it has no music of its own, so it already plays its zone's
INCLUDE_COLUMN = "#1"
SAME_COLUMN = "#3"
ZONE_COLUMNS = {"zone": ("Place", 190), "own": ("Tracks", 65), "total": ("With subzones", 95)}
MAPPED = {"official": "Retail", "suggested": "AI", "category": "AI", "Forever": "Forever"}
NOT_RECORDED = "N/A"

# MPEG Layer III frame tables: kbps by bitrate index, Hz by sample rate index. MPEG 2 and 2.5 share a row.
MP3_KBPS = {
    True: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    False: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}
MP3_HZ = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
MP3_SYNC_SEARCH = 1 << 20  # how far past the ID3 tag the first frame may be


# -----------------------------------------------------------------------------
# Data.lua
# -----------------------------------------------------------------------------
TOKEN = re.compile(
    r"""\s+|--[^\n]*
    |(?P<string>"(?:[^"\\]|\\.)*")
    |(?P<number>-?\d+(?:\.\d+)?)
    |(?P<name>[A-Za-z_]\w*)
    |(?P<symbol>[{}\[\]=,;.])""",
    re.VERBOSE,
)
ESCAPE = re.compile(r"\\(.)", re.DOTALL)
ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}


def unquote(text):
    return ESCAPE.sub(lambda m: ESCAPES.get(m[1], m[1]), text[1:-1])


def tokenize(text, pos):
    tokens = []
    while pos < len(text):
        match = TOKEN.match(text, pos)
        if not match:
            line = text.count("\n", 0, pos) + 1
            raise ValueError(f"Data.lua line {line}: can't read {text[pos:pos + 30]!r}")
        pos = match.end()
        if match.lastgroup:
            tokens.append((match.lastgroup, match[match.lastgroup]))
    return tokens


class TableParser:
    """Reads Lua tables into dicts. List items get keys from 1, as in Lua."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.at = 0

    def take(self, expected=None):
        token = self.tokens[self.at]
        if expected and token[1] != expected:
            raise ValueError(f"Data.lua: expected {expected!r}, found {token[1]!r}")
        self.at += 1
        return token

    def peek(self, ahead=0):
        return self.tokens[self.at + ahead][1]

    def value(self):
        kind, text = self.take()
        if kind == "string":
            return unquote(text)
        if kind == "number":
            return float(text) if "." in text else int(text)
        if text == "{":
            return self.table()
        if text in ("true", "false"):
            return text == "true"
        raise ValueError(f"Data.lua: unexpected {text!r}")

    def table(self):
        table = {}
        index = 1
        while self.peek() != "}":
            if self.peek() == "[":
                self.take("[")
                key = self.value()
                self.take("]")
                self.take("=")
                table[key] = self.value()
            elif self.peek(1) == "=":
                key = self.take()[1]
                self.take("=")
                table[key] = self.value()
            else:
                table[index] = self.value()
                index += 1
            if self.peek() in (",", ";"):
                self.take()
        self.take("}")
        return table


def load_data(path=DATA):
    """Returns ns's tables: Tracks, Lists, Native, NativeLists, Categories and Zones."""
    text = path.read_text(encoding="utf-8-sig")
    data = {}
    for match in re.finditer(r"^ns\.(\w+)\s*=\s*\{", text, re.MULTILINE):
        parser = TableParser(tokenize(text, match.end() - 1))
        parser.take("{")
        data[match[1]] = parser.table()
    missing = {"Tracks", "Lists", "Native", "NativeLists", "Categories", "Zones"} - data.keys()
    if missing:
        raise ValueError("Data.lua has no " + ", ".join(sorted(missing)))
    data["Info"] = {"places": {}, "categories": {}}
    if TESTER_INFO.exists():
        data["Info"] = json.loads(TESTER_INFO.read_text(encoding="utf-8"))
    return data


def load_native_paths():
    """File ID -> path under music/, from the cached listfile. Optional: names only."""
    paths = {}
    if LISTFILE.exists():
        with LISTFILE.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.reader(f, delimiter=";"):
                if len(row) >= 2 and row[0].isdigit():
                    paths[int(row[0])] = re.sub(r"^sound/music/", "", row[1], flags=re.I)
    return paths


def seq(table):
    return [table[i] for i in range(1, len(table) + 1)]


# -----------------------------------------------------------------------------
# Pools: the same rules as Resolve, BuildPool and Choose in Core.lua
# -----------------------------------------------------------------------------
def resolve(data, zone, sub, suggestions=True, categories=True, zone_music=False, uncategorized=True):
    z = data["Zones"].get(zone)
    if not z:
        return 0, 0, 0, 0
    o, s, n, c = z.get("o", 0), z.get("s", 0), z.get("n", 0), 0
    here = z.get("subs", {}).get(sub)
    if here:
        if zone_music or (uncategorized and "c" not in here):
            # It replaces only the lists it has, and official music of its own still
            # doesn't take its zone's suggestions.
            if "o" in here:
                o, s = here["o"], 0
            s = here.get("s", s)
            n = here.get("n", n)
        elif "o" in here or "s" in here or "n" in here:
            # A place with music of its own plays only that, as in the game.
            o, s, n = here.get("o", 0), here.get("s", 0), here.get("n", 0)
        # A category adds to whichever it is.
        c = here.get("c", c)
    if not suggestions:
        s = 0
    if not categories:
        c = 0
    return o, s, n, c


def list_owners(data, zone, sub, zone_music=False, uncategorized=True):
    """Whose list each group comes from, as resolve picks them: a subzone without music of
    its own shows its zone's tracks, and unticking one of those is for the whole zone."""
    z = data["Zones"].get(zone) or {}
    here = z.get("subs", {}).get(sub)
    own = rm.place_where(zone, sub)
    if not here:
        return {"official": zone, "suggested": zone, "native": zone}
    if zone_music or (uncategorized and "c" not in here):
        # A list with every track unticked isn't in Data.lua, but its tracks stay listed.
        unticked = data["Info"]["places"].get(own, {}).get("unchecked", {})
        return {
            "official": own if "o" in here else zone,
            "suggested": own if "s" in here or unticked.get("suggested") else (None if "o" in here else zone),
            # The zone's Forever tracks play here then, so the pool's still belong to the zone.
            "native": own if "n" in here else zone,
            "native_unticked": own if unticked.get("native") else None,
        }
    if "o" in here or "s" in here or "n" in here:
        return {"official": own, "suggested": own, "native": own}
    return {"official": zone, "suggested": zone, "native": zone}


def reasons_text(reasons):
    """Each set a pick came from, with the note written beside it if there was one."""
    if not reasons:
        return NOT_RECORDED
    return "; ".join(f"{retail_set}: {note or NOT_RECORDED}" for retail_set, note in reasons)


def category_name(data, c):
    category = data["Categories"].get(c)
    return category["name"] if category else ""


class Entry:
    def __init__(self, track_id, kind, label, length, path, known_length=True,
                 why=NOT_RECORDED, scope=None, checked=True):
        self.id = track_id
        self.kind = kind
        self.label = label
        self.length = length
        self.path = path
        self.known_length = known_length
        self.why = why
        self.scope = scope      # what unticking it applies to: ("place" or "category", its name)
        self.checked = checked

    @property
    def mapped(self):
        return MAPPED[self.kind]

    @property
    def applies_to(self):
        if not self.scope:
            return ""
        kind, where = self.scope
        return f"Category: {where}" if kind == "category" else where.replace(" | ", " > ")

    @property
    def playable(self):
        return self.path is not None and self.path.exists()


def retail_why(data, kind, where, file):
    if kind == "category":
        info = data["Info"]["categories"].get(where, {})
        return reasons_text(info.get("why", {}).get(file))
    info = data["Info"]["places"].get(where, {})
    if kind == "suggested":
        return reasons_text(info.get("suggested_why", {}).get(file))
    retail_set = info.get("retail_set")
    return f"Blizzard's own table: retail plays {retail_set} here." if retail_set else NOT_RECORDED


def retail_entry(data, file, length, kind, where, checked=True):
    scope = ("category" if kind == "category" else "place", where)
    return Entry(file, kind, file, length, MUSIC / file, why=retail_why(data, kind, where, file),
                 scope=scope, checked=checked)


def native_entry(data, native_paths, fid, where, length=None, checked=True):
    rel = native_paths.get(fid)
    length = length or data["Native"].get(fid)
    info = data["Info"]["places"].get(where, {})
    forever_set = info.get("forever_set")
    alias = info.get("alias_why", {}).get(str(fid))
    return Entry(
        fid,
        "Forever",
        rel or f"Forever's track {fid}",
        length or NATIVE_LENGTH,
        MUSIC / rel if rel else None,
        known_length=length is not None,
        why=alias or (f"The game's own music here: {forever_set}." if forever_set else NOT_RECORDED),
        scope=("place", where),
        checked=checked,
    )


def build_pool(data, native_paths, o, s, n, c, owners=None):
    owners = owners or {}
    lists = data["Lists"]
    category = data["Categories"].get(c)
    category_list = lists.get(category["list"], {}) if category else {}

    def retail(list_table, kind, where):
        return [retail_entry(data, *seq(data["Tracks"][i]), kind, where) for i in seq(list_table)]

    return {
        "official": retail(lists.get(o, {}), "official", owners.get("official")),
        "suggested": retail(lists.get(s, {}), "suggested", owners.get("suggested")),
        "category": retail(category_list, "category", category["name"] if category else None),
        "forever": [
            native_entry(data, native_paths, f, owners.get("native")) for f in seq(data["NativeLists"].get(n, {}))
        ],
    }


def unique_track_counts(data, native_paths):
    """zone -> (unique tracks in the zone's own lists, the same including its subzones and their
    categories). Unticked tracks aren't in Data.lua, so they don't count. A Forever track and a
    retail pick with the same file under music/ are one track."""

    def retail(list_id):
        return {seq(data["Tracks"][i])[0].replace("\\", "/").lower() for i in seq(data["Lists"].get(list_id, {}))}

    def forever(list_id):
        found = set()
        for fid in seq(data["NativeLists"].get(list_id, {})):
            rel = native_paths.get(fid)
            found.add(rel.replace("\\", "/").lower() if rel else fid)
        return found

    def tracks(place):
        return retail(place.get("o", 0)) | retail(place.get("s", 0)) | forever(place.get("n", 0))

    counts = {}
    for name, zone in data["Zones"].items():
        own = tracks(zone)
        total = set(own)
        for sub in zone.get("subs", {}).values():
            total |= tracks(sub)
            category = data["Categories"].get(sub.get("c"))
            if category:
                total |= retail(category["list"])
        counts[name] = (len(own), len(total))
    return counts


def unticked_entries(data, native_paths, c, owners=None):
    """The tracks unticked for what's showing: listed, but not in the pool."""
    owners = owners or {}
    places = data["Info"]["places"]
    found = {"official": [], "suggested": [], "category": [], "forever": []}
    for kind in ("official", "suggested"):
        where = owners.get(kind)
        for file, length in places.get(where, {}).get("unchecked", {}).get(kind, []):
            found[kind].append(retail_entry(data, file, length, kind, where, checked=False))
    for where in dict.fromkeys((owners.get("native_unticked"), owners.get("native"))):
        for fid, length in places.get(where, {}).get("unchecked", {}).get("native", []):
            found["forever"].append(native_entry(data, native_paths, fid, where, length, checked=False))
    name = category_name(data, c)
    for file, length in data["Info"]["categories"].get(name, {}).get("unchecked", []):
        found["category"].append(retail_entry(data, file, length, "category", name, checked=False))
    return found


def choose(pool, mix, suggest_share, category_share, recent, missing, rng=random):
    def roll(percent):
        return rng.randint(1, 100) <= percent

    official = [e for e in pool["official"] if e.id not in missing]
    suggested = [e for e in pool["suggested"] if e.id not in missing]
    category = [e for e in pool["category"] if e.id not in missing]
    forever = [e for e in pool["forever"] if e.id not in missing]
    retail = official
    if suggested and (not official or roll(suggest_share)):
        retail = suggested
    if category and (not retail or roll(category_share)):
        retail = category
    chosen = retail
    if not retail or (forever and not roll(mix)):
        chosen = forever
    if not chosen:
        return None
    fresh = [e for e in chosen if e.id not in recent]
    return rng.choice(fresh or chosen)


# -----------------------------------------------------------------------------
# Audio, through Windows' MCI: nothing to install
# -----------------------------------------------------------------------------
class MciError(Exception):
    pass


def mp3_frame(data, at):
    """(bytes, seconds) of the Layer III frame at this offset, or None if there isn't one."""
    if at + 4 > len(data) or data[at] != 0xFF or data[at + 1] & 0xE0 != 0xE0:
        return None
    version = (data[at + 1] >> 3) & 3
    layer = (data[at + 1] >> 1) & 3
    bitrate = data[at + 2] >> 4
    rate = (data[at + 2] >> 2) & 3
    if version == 1 or layer != 1 or bitrate in (0, 15) or rate == 3:
        return None
    mpeg1 = version == 3
    hz = MP3_HZ[version][rate]
    size = (144 if mpeg1 else 72) * MP3_KBPS[mpeg1][bitrate] * 1000 // hz + ((data[at + 2] >> 1) & 1)
    return size, (1152 if mpeg1 else 576) / hz


def mp3_length_ms(path):
    """Counts an MP3's frames, or returns 0 if it isn't one.

    MCI divides the file size by the first frame's bitrate, which is far off for many
    VBR files: it calls the 3:59 wc3_lordaeron_fall.mp3 14:52.
    """
    data = Path(path).read_bytes()
    at = 0
    if data[:3] == b"ID3":
        at = 10 + (data[6] << 21 | data[7] << 14 | data[8] << 7 | data[9])
    for at in range(at, min(at + MP3_SYNC_SEARCH, len(data))):
        frame = mp3_frame(data, at)
        if frame and mp3_frame(data, at + frame[0]):
            break
    else:
        return 0
    seconds = 0.0
    while frame:
        seconds += frame[1]
        at += frame[0]
        frame = mp3_frame(data, at)
    return int(seconds * 1000)


class Player:
    ALIAS = "retailmusic"

    def __init__(self):
        self.open = False
        self.paused = False
        self.volume = 700

    @staticmethod
    def _send(command):
        buffer = ctypes.create_unicode_buffer(256)
        error = ctypes.windll.winmm.mciSendStringW(command, buffer, 256, 0)
        if error:
            message = ctypes.create_unicode_buffer(256)
            ctypes.windll.winmm.mciGetErrorStringW(error, message, 256)
            raise MciError(message.value or f"MCI error {error}")
        return buffer.value

    def play(self, path):
        self.stop()
        self._send(f'open "{path}" type mpegvideo alias {self.ALIAS}')
        self.open = True
        self._send(f"set {self.ALIAS} time format milliseconds")
        self.set_volume(self.volume)
        self._send(f"play {self.ALIAS}")

    def stop(self):
        if self.open:
            self._send(f"close {self.ALIAS}")
        self.open = False
        self.paused = False

    def toggle_pause(self):
        if self.open:
            self._send(f"{'resume' if self.paused else 'pause'} {self.ALIAS}")
            self.paused = not self.paused

    def seek(self, ms):
        if self.open:
            self._send(f"play {self.ALIAS} from {int(ms)}")
            if self.paused:
                self._send(f"pause {self.ALIAS}")

    def set_volume(self, volume):
        self.volume = int(volume)
        if self.open:
            self._send(f"setaudio {self.ALIAS} volume to {self.volume}")

    def length(self):
        return int(self._send(f"status {self.ALIAS} length") or 0) if self.open else 0

    def position(self):
        return int(self._send(f"status {self.ALIAS} position") or 0) if self.open else 0

    def finished(self):
        return self.open and self._send(f"status {self.ALIAS} mode") == "stopped"


# -----------------------------------------------------------------------------
# The window
# -----------------------------------------------------------------------------
def clock(seconds):
    seconds = int(seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


class App:
    def __init__(self, root):
        self.root = root
        self.player = Player()
        self.native_paths = load_native_paths()
        self.data = None
        self.pool = None
        self.unticked = None     # tracks listed, but not in the pool
        self.keep_view = False   # the next fill_tree keeps the scroll position
        self.build = None        # the running rebuild of Data.lua
        self.build_after = None
        self.build_wanted = False
        self.rows = {}           # tree row -> Entry
        self.current = None      # the Entry playing
        self.shuffling = False
        self.recent = []
        self.missing = set()
        self.seeking = False
        self.limit_ms = 0        # where the addon's timer would end this track
        self.zone = None
        self.sub = None
        self.shown_subs = []
        self.shown_zones = []
        self.track_counts = {}   # zone -> (its own unique tracks, including subzones)
        self.zone_sort = ("zone", False)  # the list's sort column, and whether it's descending
        self.category = None     # the category picked in the Categories tab
        self.shown_categories = []
        self.addon_active = False

        root.title("Retail Music tester")
        root.geometry("1320x760")
        root.minsize(860, 600)
        self.build_ui()
        self.reload()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(TICK_MS, self.tick)

    # --- Layout ---------------------------------------------------------------
    def build_ui(self):
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        panes = ttk.PanedWindow(root, orient="horizontal")
        panes.grid(row=0, column=0, sticky="nsew", padx=8, pady=(8, 4))

        self.browse = ttk.Notebook(panes)
        panes.add(self.browse, weight=1)

        places = ttk.Frame(self.browse, padding=4)
        places.columnconfigure(0, weight=1)
        places.rowconfigure(2, weight=3)
        places.rowconfigure(4, weight=2)
        self.browse.add(places, text="Zones")

        by_category = ttk.Frame(self.browse, padding=4)
        by_category.columnconfigure(0, weight=1)
        by_category.rowconfigure(1, weight=3)
        by_category.rowconfigure(3, weight=2)
        self.browse.add(by_category, text="Categories")
        self.browse.bind("<<NotebookTabChanged>>", lambda _: self.place_changed())

        ttk.Label(by_category, text="Category").grid(row=0, column=0, sticky="w")
        self.category_list = self.listbox(by_category, 1)
        self.category_list.bind("<<ListboxSelect>>", lambda _: self.category_selected())
        ttk.Label(by_category, text="Subzones using it").grid(row=2, column=0, sticky="w", pady=(4, 0))
        self.category_places = self.listbox(by_category, 3)

        self.filter = tk.StringVar()
        self.filter.trace_add("write", lambda *_: self.fill_zones())
        search = ttk.Frame(places)
        search.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        search.columnconfigure(1, weight=1)
        ttk.Label(search, text="Search").grid(row=0, column=0, padx=(0, 6))
        ttk.Entry(search, textvariable=self.filter).grid(row=0, column=1, sticky="ew")
        ttk.Label(search, text="Category").grid(row=1, column=0, padx=(0, 6), pady=(4, 0))
        self.category_filter = tk.StringVar(value=ALL_CATEGORIES)
        self.category_box = ttk.Combobox(search, textvariable=self.category_filter, state="readonly")
        self.category_box.grid(row=1, column=1, sticky="ew", pady=(4, 0))
        self.category_box.bind("<<ComboboxSelected>>", lambda _: self.fill_zones())

        self.type_tabs = ttk.Notebook(places, height=1)
        self.type_tabs.grid(row=1, column=0, sticky="ew")
        for _ in PLACE_TYPES:
            self.type_tabs.add(ttk.Frame(self.type_tabs))
        self.type_tabs.select(len(PLACE_TYPES) - 1)  # Zones
        self.type_tabs.bind("<<NotebookTabChanged>>", lambda _: self.fill_zones())
        self.zones = self.zone_tree(places, 2)
        self.zones.bind("<<TreeviewSelect>>", lambda _: self.zone_picked())
        ttk.Label(places, text="Subzone").grid(row=3, column=0, sticky="w", pady=(4, 0))
        self.subs = self.subzone_tree(places, 4)
        self.subs.bind("<<TreeviewSelect>>", lambda _: self.sub_selected())
        self.subs.bind("<Button-1>", self.subs_click)
        self.subs.bind("<space>", lambda _: self.toggle_same(self.subs.focus()))

        right = ttk.Frame(panes)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        panes.add(right, weight=3)

        self.place_text = tk.StringVar()
        ttk.Label(right, textvariable=self.place_text).grid(row=0, column=0, sticky="w", pady=(0, 4))

        tree_frame = ttk.Frame(right)
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            tree_frame, columns=("include", "track", "length", "source", "mapped", "applies", "why"), show="headings"
        )
        for column, title, width, stretch in (
            ("include", "Use", 40, False),
            ("track", "Track (double-click to play)", 320, True),
            ("length", "Length", 55, False),
            ("source", "Source", 70, False),
            ("mapped", "Mapped", 65, False),
            ("applies", "Unticking applies to", 190, False),
            ("why", "Why", WHY_MIN_WIDTH, False),
        ):
            self.tree.heading(column, text=title, anchor="w")
            # The minimum keeps a wide Why from squeezing the Track column.
            self.tree.column(column, width=width, minwidth=width, stretch=stretch, anchor="w")
        self.tree.tag_configure("unplayable", foreground="#999999")
        self.tree.tag_configure("unticked", foreground="#a0a0a0")
        self.tree.tag_configure("locked", foreground="#a0a0a0")
        self.tree.tag_configure("playing", background="#cde8ff")
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(tree_frame, command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        across = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        across.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=across.set)
        self.tree.bind("<Button-1>", self.tree_click)
        self.tree.bind("<Double-1>", self.play_row)
        self.tree.bind("<Return>", self.play_row)
        self.tree.bind("<space>", lambda _: self.toggle_row(self.tree.focus()))

        # Now playing
        now = ttk.Frame(root)
        now.grid(row=1, column=0, sticky="ew", padx=8, pady=4)
        now.columnconfigure(0, weight=1)
        self.now_text = tk.StringVar(value="Stopped")
        ttk.Label(now, textvariable=self.now_text, font=("Segoe UI", 10, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        self.seek = ttk.Scale(now, from_=0, to=1)
        self.seek.grid(row=1, column=0, sticky="ew")
        self.seek.bind("<Button-1>", self.seek_drag)
        self.seek.bind("<B1-Motion>", self.seek_drag)
        self.seek.bind("<ButtonRelease-1>", self.seek_release)
        self.time_text = tk.StringVar(value="0:00 / 0:00")
        ttk.Label(now, textvariable=self.time_text, width=20, anchor="e").grid(row=1, column=1)

        # Controls
        controls = ttk.Frame(root)
        controls.grid(row=2, column=0, sticky="ew", padx=8, pady=4)
        ttk.Button(controls, text="Shuffle / Next", command=self.shuffle_next).pack(side="left")
        self.pause_button = ttk.Button(controls, text="Pause", command=self.toggle_pause)
        self.pause_button.pack(side="left", padx=4)
        ttk.Button(controls, text="Stop", command=self.stop).pack(side="left")

        self.volume = self.slider(controls, "Volume", 70, lambda v: self.player.set_volume(float(v) * 10))
        self.mix = self.slider(controls, "Retail mix", DEFAULT_MIX)
        ttk.Button(controls, text="Reload Data.lua", command=self.reload).pack(side="right")

        sources = ttk.Frame(root)
        sources.grid(row=3, column=0, sticky="ew", padx=8, pady=4)
        self.suggestions = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            sources, text="Suggestions", variable=self.suggestions, command=self.place_changed
        ).pack(side="left")
        self.share = self.slider(sources, "Suggestion share", DEFAULT_SUGGEST_SHARE)
        self.categories = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            sources, text="Categories", variable=self.categories, command=self.place_changed
        ).pack(side="left", padx=(14, 0))
        self.category_share = self.slider(sources, "Category share", DEFAULT_CATEGORY_SHARE)
        self.zone_music = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            sources, text="Subzones also play zone music", variable=self.zone_music, command=self.place_changed
        ).pack(side="left", padx=(14, 0))
        self.uncategorized = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            sources, text="Subzones without a category play zone music", variable=self.uncategorized,
            command=self.place_changed
        ).pack(side="left", padx=(14, 0))

        # Log
        log_frame = ttk.Frame(root)
        log_frame.grid(row=4, column=0, sticky="ew", padx=8, pady=(4, 8))
        log_frame.columnconfigure(0, weight=1)
        self.log_box = tk.Text(log_frame, height=7, state="disabled", wrap="word", font=("Consolas", 9))
        self.log_box.grid(row=0, column=0, sticky="ew")
        log_scroll = ttk.Scrollbar(log_frame, command=self.log_box.yview)
        log_scroll.grid(row=0, column=1, sticky="ns")
        self.log_box.configure(yscrollcommand=log_scroll.set)

        # Wide enough for the Subzone list's columns. It can only be set once the window has its size.
        def place_sash(_event):
            panes.unbind("<Map>")
            panes.update_idletasks()
            panes.sashpos(0, BROWSE_WIDTH)

        panes.bind("<Map>", place_sash)

    @staticmethod
    def listbox(parent, row):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        box = tk.Listbox(frame, exportselection=False, activestyle="none")
        box.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(frame, command=box.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        box.configure(yscrollcommand=scroll.set)
        return box

    def zone_tree(self, parent, row):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        tree = ttk.Treeview(frame, columns=tuple(ZONE_COLUMNS), show="headings", selectmode="browse")
        for column, (title, width) in ZONE_COLUMNS.items():
            tree.heading(column, text=title, anchor="w", command=lambda c=column: self.sort_zones(c))
            tree.column(column, width=width, minwidth=width, stretch=column == "zone", anchor="w")
        tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(frame, command=tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        tree.configure(yscrollcommand=scroll.set)
        return tree

    @staticmethod
    def subzone_tree(parent, row):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        tree = ttk.Treeview(frame, columns=("sub", "category", "same"), show="headings", selectmode="browse")
        for column, title, width, stretch in (
            ("sub", "Subzone", 150, True),
            ("category", "Category", 90, False),
            ("same", "Same as zone", 85, False),
        ):
            tree.heading(column, text=title, anchor="w")
            tree.column(column, width=width, minwidth=width, stretch=stretch, anchor="w")
        tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(frame, command=tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        tree.configure(yscrollcommand=scroll.set)
        return tree

    @staticmethod
    def slider(parent, label, value, command=None):
        ttk.Label(parent, text=label).pack(side="left", padx=(14, 4))
        variable = tk.DoubleVar(value=value)
        text = tk.StringVar(value=f"{value}%")

        def changed(raw):
            text.set(f"{float(raw):.0f}%")
            if command:
                command(raw)

        ttk.Scale(parent, from_=0, to=100, variable=variable, length=90, command=changed).pack(side="left")
        ttk.Label(parent, textvariable=text, width=5).pack(side="left")
        return variable

    # --- Places ---------------------------------------------------------------
    def reload(self):
        if self.build:
            self.log("Data.lua is being rebuilt: it reloads by itself when that's done.")
            return
        try:
            self.data = load_data()
        except (OSError, ValueError, IndexError) as error:
            messagebox.showerror("Can't read Data.lua", str(error))
            if self.data is None:
                self.root.destroy()
            return
        self.missing.clear()
        self.track_counts = unique_track_counts(self.data, self.native_paths)
        self.log(
            f"Read Data.lua: {len(self.data['Zones'])} zones, {len(self.data['Tracks'])} tracks, "
            f"{len(self.data['Native'])} Forever tracks, {len(self.data['Categories'])} categories."
        )
        names = sorted(c["name"] for c in self.data["Categories"].values())
        self.category_box.configure(values=[ALL_CATEGORIES] + names)
        if self.category_filter.get() not in names:
            self.category_filter.set(ALL_CATEGORIES)
        self.fill_categories()
        self.fill_zones()
        self.place_changed()

    def category_at(self, zone, sub):
        """The category's name a place plays from, whether or not categories are ticked."""
        return category_name(self.data, resolve(self.data, zone, sub)[3])

    def matches(self, zone):
        """Whether the search and category find the zone, and which of its subzones to list."""
        query = self.filter.get().strip().lower()
        subs = list(self.data["Zones"][zone].get("subs", {}))
        wanted = self.category_filter.get()
        if wanted != ALL_CATEGORIES:
            subs = [s for s in subs if self.category_at(zone, s) == wanted]
            if not subs:
                return False, []
        if not query or query in zone.lower():
            return True, subs
        hits = [s for s in subs if query in s.lower()]
        return bool(hits), hits

    def fill_zones(self):
        found = [z for z in sorted(self.data["Zones"], key=str.lower) if self.matches(z)[0]]
        place_type = lambda z: self.data["Zones"][z].get("type", "zone")
        # The counts show where a search's hits are when the open tab has none.
        for at, (kind, title) in enumerate(PLACE_TYPES):
            self.type_tabs.tab(at, text=f"{title} ({sum(place_type(z) == kind for z in found)})")
        wanted_type = PLACE_TYPES[self.type_tabs.index("current")][0]
        names = [z for z in found if place_type(z) == wanted_type]
        column, descending = self.zone_sort
        if column != "zone":
            at = 0 if column == "own" else 1
            names.sort(key=lambda z: self.track_counts[z][at], reverse=descending)
        elif descending:
            names.reverse()
        self.shown_zones = names
        self.zones.delete(*self.zones.get_children())
        for at, zone in enumerate(names):
            self.zones.insert("", "end", iid=str(at), values=(zone, *self.track_counts[zone]))
        if names:
            at = str(names.index(self.zone) if self.zone in names else 0)
            self.zones.selection_set(at)
            self.zones.focus(at)
            self.zones.see(at)
            self.zone_selected()
        else:
            self.subs.delete(*self.subs.get_children())
            self.shown_subs = []

    def sort_zones(self, column):
        """A click reverses the column already sorted. Counts start highest first."""
        current, descending = self.zone_sort
        self.zone_sort = (column, not descending if column == current else column != "zone")
        for name, (title, _) in ZONE_COLUMNS.items():
            arrow = (" ▼" if self.zone_sort[1] else " ▲") if name == column else ""
            self.zones.heading(name, text=title + arrow)
        self.fill_zones()

    def zone_picked(self):
        """Filling the list selects a row too, and has already dealt with it."""
        selected = self.zones.selection()
        if selected and self.shown_zones[int(selected[0])] != self.zone:
            self.zone_selected()

    def zone_selected(self):
        selected = self.zones.selection()
        if not selected:
            return
        zone = self.shown_zones[int(selected[0])]
        changed = zone != self.zone
        self.zone = zone
        self.shown_subs = [WHOLE_ZONE] + sorted(self.matches(zone)[1], key=str.lower)
        if self.sub not in self.shown_subs or changed:
            self.sub = WHOLE_ZONE
            place_changed = True
        else:
            place_changed = False
        self.subs.delete(*self.subs.get_children())
        for at, shown in enumerate(self.shown_subs):
            sub = "" if shown == WHOLE_ZONE else shown
            self.subs.insert(
                "", "end", iid=str(at),
                values=(shown, self.category_at(zone, sub), self.same_mark(zone, sub)),
            )
        at = str(self.shown_subs.index(self.sub))
        self.subs.selection_set(at)
        self.subs.focus(at)
        self.subs.see(at)
        if place_changed:
            self.place_changed()

    def sub_selected(self):
        selected = self.subs.selection()
        if selected and self.shown_subs[int(selected[0])] != self.sub:
            self.sub = self.shown_subs[int(selected[0])]
            self.place_changed()

    # --- Same as zone: mapping/same_as_zone.csv, then Data.lua ------------------
    def same_state(self, zone, sub):
        """True if ticked, False if it could be, None if it doesn't have its zone's Forever tracks."""
        return self.data["Info"]["places"].get(rm.place_where(zone, sub), {}).get("same_as_zone") if sub else None

    def inherits_zone(self, zone, sub):
        """True if it has no lists or category of its own, so it already plays its zone's."""
        here = self.data["Zones"][zone].get("subs", {}).get(sub)
        return bool(sub) and here is not None and not any(key in here for key in "osnc")

    def same_mark(self, zone, sub):
        state = self.same_state(zone, sub)
        if state is None:
            return INHERITS if self.inherits_zone(zone, sub) else ""
        return TICKED if state else UNTICKED

    def subs_click(self, event):
        if self.subs.identify_region(event.x, event.y) == "cell" and self.subs.identify_column(event.x) == SAME_COLUMN:
            self.toggle_same(self.subs.identify_row(event.y))

    def toggle_same(self, row):
        if not row:
            return
        shown = self.shown_subs[int(row)]
        if shown == WHOLE_ZONE:
            return
        if self.inherits_zone(self.zone, shown):
            self.log(f"{shown} has no music of its own, so it already plays {self.zone}'s.")
            return
        if self.same_state(self.zone, shown) is None:
            self.log(f"{shown} doesn't have {self.zone}'s Forever tracks, so it can't be same as zone.")
            return
        where = rm.place_where(self.zone, shown)
        try:
            places = rm.read_same_as_zone()
            ticked = where not in places
            places.symmetric_difference_update({where})
            rm.write_same_as_zone(places)
        except OSError as error:
            messagebox.showerror("Can't save the tick", str(error))
            return
        self.subs.set(row, "same", TICKED if ticked else UNTICKED)
        self.log(f"{self.zone} > {shown}: {'same as zone' if ticked else 'plays its own lists'}. Rebuilding...")
        self.queue_build()

    def fill_categories(self):
        categories = self.data["Categories"]
        self.shown_categories = sorted(categories, key=lambda c: categories[c]["name"].lower())
        self.category_list.delete(0, "end")
        for c in self.shown_categories:
            tracks = len(self.data["Lists"].get(categories[c]["list"], {}))
            self.category_list.insert("end", f"{categories[c]['name']}   ({tracks})")
        if self.category not in self.shown_categories:
            self.category = self.shown_categories[0] if self.shown_categories else None
        if self.category is not None:
            at = self.shown_categories.index(self.category)
            self.category_list.selection_set(at)
            self.category_list.see(at)
        self.fill_category_places()

    def fill_category_places(self):
        self.category_places.delete(0, "end")
        for zone in sorted(self.data["Zones"], key=str.lower):
            subs = self.data["Zones"][zone].get("subs", {})
            for sub in sorted(subs, key=str.lower):
                if subs[sub].get("c") == self.category:
                    self.category_places.insert("end", f"{zone} > {sub}")

    def category_selected(self):
        selected = self.category_list.curselection()
        if selected and self.shown_categories[selected[0]] != self.category:
            self.category = self.shown_categories[selected[0]]
            self.fill_category_places()
            self.place_changed()

    def in_category_tab(self):
        return self.browse.index("current") == 1

    def show_category(self):
        """Fills the pool with one category's tracks alone, whatever the checkboxes say."""
        self.pool = build_pool(self.data, self.native_paths, 0, 0, 0, self.category)
        self.unticked = unticked_entries(self.data, self.native_paths, self.category)
        self.addon_active = True
        name = category_name(self.data, self.category)
        self.place_text.set(
            f"Category {name}: {len(self.pool['category'])} tracks, "
            f"used by {self.category_places.size()} subzones.{self.unticked_text()}"
        )
        self.fill_tree()
        if self.shuffling:
            self.log(f"Now in category {name}")
            self.enter_pool()

    def place_changed(self):
        if not self.data:
            return
        if self.in_category_tab():
            if self.category is not None:
                self.show_category()
            return
        if not self.zone:
            return
        sub = "" if self.sub == WHOLE_ZONE else self.sub
        o, s, n, c = resolve(
            self.data, self.zone, sub, self.suggestions.get(), self.categories.get(), self.zone_music.get(),
            self.uncategorized.get()
        )
        owners = list_owners(self.data, self.zone, sub, self.zone_music.get(), self.uncategorized.get())
        if not self.suggestions.get():
            owners["suggested"] = None
        self.pool = build_pool(self.data, self.native_paths, o, s, n, c, owners)
        self.unticked = unticked_entries(self.data, self.native_paths, c, owners)
        self.addon_active = bool(o or s or c)
        where = self.zone + (f" > {sub}" if sub else "")
        state = "" if self.addon_active else "   Addon stays out here: the game's own music plays."
        if self.follows_zone():
            state += f"   Same as zone: tick its tracks in {self.zone}."
        name = category_name(self.data, c)
        category = f"{len(self.pool['category'])} category ({name})" if name else "0 category"
        self.place_text.set(
            f"{where}: {len(self.pool['official'])} official, {len(self.pool['suggested'])} suggested, "
            f"{category}, {len(self.pool['forever'])} Forever.{self.unticked_text()}{state}"
        )
        self.fill_tree()
        if self.shuffling:
            self.log(f"Now in {where}")
            self.enter_pool()

    def unticked_text(self):
        count = sum(map(len, self.unticked.values()))
        return f" {count} unticked." if count else ""

    def fill_tree(self):
        view = self.tree.yview()[0] if self.keep_view else 0
        across = self.tree.xview()[0] if self.keep_view else 0
        self.tree.delete(*self.tree.get_children())
        self.rows.clear()
        font = tkfont.nametofont("TkDefaultFont")
        why_width = WHY_MIN_WIDTH
        for group in ("official", "suggested", "category", "forever"):
            for entry in sorted(self.pool[group] + self.unticked[group], key=lambda e: e.id):
                note = ""
                if not entry.playable:
                    note = "  (in game only)" if entry.kind == "Forever" else "  (file missing)"
                length = clock(entry.length) + ("" if entry.known_length else "?")
                row = self.tree.insert(
                    "", "end",
                    values=(TICKED if entry.checked else UNTICKED, entry.label + note, length,
                            entry.kind, entry.mapped, entry.applies_to, entry.why),
                    tags=self.row_tags(entry),
                )
                self.rows[row] = entry
                why_width = max(why_width, font.measure(entry.why) + CELL_PADDING)
        self.tree.column("why", width=why_width)
        self.tree.update_idletasks()
        self.tree.yview_moveto(view)
        self.tree.xview_moveto(across)

    def follows_zone(self):
        return self.sub != WHOLE_ZONE and self.same_state(self.zone, self.sub) is True

    def locked(self, entry):
        """A category's tracks change every subzone using it, so only its tab can tick them.
        A subzone that's same as zone shows the zone's tracks, so only the zone can tick those."""
        if not entry.scope or self.in_category_tab():
            return False
        return entry.scope[0] == "category" or self.follows_zone()

    def row_tags(self, entry):
        locked = ("locked",) if self.locked(entry) else ()
        if self.current and entry.id == self.current.id:
            return ("playing", *locked)
        if locked:
            return locked
        if not entry.checked:
            return ("unticked",)
        return () if entry.playable else ("unplayable",)

    def refresh_row_tags(self):
        for row, entry in self.rows.items():
            self.tree.item(row, tags=self.row_tags(entry))

    # --- Ticks: mapping/unchecked.csv, then Data.lua ----------------------------
    def tree_click(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell" and self.tree.identify_column(event.x) == INCLUDE_COLUMN:
            self.toggle_row(self.tree.identify_row(event.y))

    def toggle_row(self, row):
        entry = self.rows.get(row)
        if not entry or not entry.scope:
            return
        if self.locked(entry):
            if entry.scope[0] == "category":
                self.log(f"Tick {entry.scope[1]}'s tracks in the Categories tab: {entry.label}")
            else:
                self.log(f"{self.sub} is same as zone, so tick this in {self.zone}: {entry.label}")
            return
        key = (*entry.scope, str(entry.id))
        try:
            unchecked = rm.read_unchecked()
            if entry.checked:
                unchecked[key] = unchecked.get(key, "")
            else:
                unchecked.pop(key, None)
            rm.write_unchecked(unchecked)
        except OSError as error:
            messagebox.showerror("Can't save the tick", str(error))
            return
        entry.checked = not entry.checked
        self.tree.set(row, "include", TICKED if entry.checked else UNTICKED)
        self.tree.item(row, tags=self.row_tags(entry))
        self.log(f"{'Ticked' if entry.checked else 'Unticked'} for {entry.applies_to}: {entry.label}")
        if entry.kind == "Forever" and not entry.checked and not self.addon_active:
            self.log("  The addon is silent here, so the game still plays this track.")
        self.queue_build()

    def queue_build(self):
        self.build_wanted = True
        if self.build is None and self.build_after is None:
            self.build_after = self.root.after(BUILD_DELAY_MS, self.start_build)

    def start_build(self):
        self.build_after = None
        self.build_wanted = False
        self.build = subprocess.Popen(
            [sys.executable, str(BUILD)], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def check_build(self):
        if not self.build or self.build.poll() is None:
            return
        output, _ = self.build.communicate()
        failed = self.build.returncode != 0
        self.build = None
        if failed:
            self.log("REBUILD FAILED:\n" + output.strip())
        else:
            for line in output.splitlines():
                if line.startswith("WARNING"):
                    self.log(line)
        if self.build_wanted:
            self.queue_build()
        elif not failed:
            self.keep_view = True
            self.reload()
            self.keep_view = False
            self.log("Data.lua updated: /reload in game to hear it.")

    def finish_builds(self):
        """A click just before closing still gets saved."""
        if self.build_after is not None:
            self.root.after_cancel(self.build_after)
            self.build_after = None
        if self.build:
            self.build.communicate()
            self.build = None
        if self.build_wanted:
            self.build_wanted = False
            subprocess.run(
                [sys.executable, str(BUILD)], cwd=ROOT, capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

    # --- Playing --------------------------------------------------------------
    def in_pool(self, entry):
        return any(e.id == entry.id for group in self.pool.values() for e in group)

    def enter_pool(self):
        """As Activate: the track playing stays if it belongs here too."""
        if not self.addon_active:
            self.halt()
            self.now_text.set("The game's own music (the addon is silent here)")
            return
        if not (self.current and self.in_pool(self.current)):
            self.next_track()

    def next_track(self):
        for _ in range(ATTEMPTS):
            entry = choose(
                self.pool, self.mix.get(), self.share.get(), self.category_share.get(), self.recent, self.missing
            )
            if not entry:
                break
            self.remember(entry)
            if entry.playable:
                if self.start(entry):
                    return
            elif entry.kind == "Forever":
                self.log(f"Rolled Forever: {entry.label} (in game only, skipped here)")
            else:
                self.missing.add(entry.id)
                self.log(f"MISSING FILE: {entry.path}")
        self.halt()
        self.now_text.set("Nothing here can be played outside the game")
        self.log("Nothing to play in this pool.")

    def remember(self, entry):
        self.recent.insert(0, entry.id)
        del self.recent[RECENT:]

    def start(self, entry):
        try:
            self.player.play(entry.path)
            actual = mp3_length_ms(entry.path) or self.player.length()
        except MciError as error:
            self.player.stop()
            self.missing.add(entry.id)
            self.log(f"CAN'T PLAY {entry.path}: {error}")
            return False
        self.current = entry
        self.limit_ms = max(entry.length, MIN_LENGTH) * 1000
        if actual:  # MCI's clock runs on in silence past the end of a VBR file
            self.limit_ms = min(self.limit_ms, actual)
        self.seek.configure(to=max(actual, 1))
        self.seek.set(0)
        self.now_text.set(f"{entry.label}  ({entry.kind})")
        self.pause_button.configure(text="Pause")
        self.log(f"Playing {entry.kind}: {entry.label}")
        if entry.known_length and abs(actual / 1000 - entry.length) > LENGTH_WARNING:
            self.log(f"  LENGTH: the file is {actual / 1000:.1f}s, Data.lua says {entry.length}s")
        self.refresh_row_tags()
        return True

    def play_row(self, event):
        row = self.tree.focus() if event.keysym == "Return" else self.tree.identify_row(event.y)
        if event.keysym != "Return" and self.tree.identify_column(event.x) == INCLUDE_COLUMN:
            # The second of two quick clicks on a checkbox is still a click on it.
            self.toggle_row(row)
            return
        entry = self.rows.get(row)
        if not entry:
            return
        if entry.playable:
            self.remember(entry)
            self.start(entry)
        else:
            self.log(f"Can't play here: {entry.label}")

    def shuffle_next(self):
        self.shuffling = True
        if self.addon_active:
            self.next_track()
        else:
            self.enter_pool()

    def toggle_pause(self):
        self.player.toggle_pause()
        self.pause_button.configure(text="Resume" if self.player.paused else "Pause")

    def halt(self):
        self.player.stop()
        self.current = None
        self.seek.set(0)
        self.time_text.set("0:00 / 0:00")
        self.now_text.set("Stopped")
        self.pause_button.configure(text="Pause")
        self.refresh_row_tags()

    def stop(self):
        self.shuffling = False
        self.halt()

    def seek_drag(self, event):
        width = max(self.seek.winfo_width(), 1)
        self.seeking = True
        self.seek.set(min(max(event.x / width, 0), 1) * float(self.seek.cget("to")))
        return "break"

    def seek_release(self, _event):
        self.seeking = False
        try:
            self.player.seek(self.seek.get())
        except MciError as error:
            self.log(f"Can't seek: {error}")
        return "break"

    def tick(self):
        self.check_build()
        try:
            if self.current and self.player.open:
                position = self.player.position()
                if not self.seeking:
                    self.seek.set(position)
                total = float(self.seek.cget("to"))
                self.time_text.set(f"{clock(position / 1000)} / {clock(total / 1000)}")
                # The game loops a track and the addon's timer ends it; here it ends at
                # whichever comes first, so a wrong length shows in the log, not as a loop.
                if not self.seeking and (self.player.finished() or position >= self.limit_ms):
                    if self.shuffling:
                        self.next_track()
                    else:
                        self.halt()
        except MciError as error:
            self.log(f"Playback error: {error}")
            self.halt()
        self.root.after(TICK_MS, self.tick)

    def log(self, message):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", message + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def close(self):
        try:
            self.player.stop()
        except MciError:
            pass
        self.finish_builds()
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use("vista")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
