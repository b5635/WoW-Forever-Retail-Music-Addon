#!/usr/bin/env python3
"""Writes site/data.js, the data the GitHub Pages site shows: every zone and subzone in
Data/Data.lua and what plays there with the addon's default settings.

Reads only committed files (Data/Data.lua, Data/TesterInfo.json, setup/manifest.tsv,
mappings/listfile_music.csv), so the Pages workflow can run it without music/ or reports/.
"""
import csv
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "data.js"

# Defaults from Core.lua. Resolve below must follow Core.lua's Resolve with these settings.
DEFAULTS = {"zoneMusic": False, "uncategorized": True, "suggestions": True, "categories": True}


USER_NOTE = re.compile(r"\buser\b", re.I)
EXPANSIONS = {"draenor": "Draenor", "legion": "Legion", "battleforazeroth": "Battle for Azeroth",
              "shadowlands": "Shadowlands", "dragonflight": "Dragonflight", "warwithin": "The War Within",
              "midnight": "Midnight", "pandaria": "Pandaria", "cataclysm": "Cataclysm"}


# --- A small reader for the Lua tables build_data.py writes ------------------------------
TOKEN = re.compile(r'\s*(?:(--[^\n]*)|("(?:[^"\\]|\\.)*")|(-?\d+(?:\.\d+)?)|([A-Za-z_]\w*)|(.))', re.S)


def tokens(text):
    for m in TOKEN.finditer(text):
        comment, string, number, name, sym = m.groups()
        if comment:
            continue
        if string:
            yield "str", json.loads(string)
        elif number:
            yield "num", float(number) if "." in number else int(number)
        elif name:
            yield "name", name
        elif sym and not sym.isspace():
            yield "sym", sym


class Reader:
    def __init__(self, text):
        self.toks = list(tokens(text))
        self.i = 0

    def peek(self, k=0):
        return self.toks[self.i + k] if self.i + k < len(self.toks) else (None, None)

    def take(self, kind=None, value=None):
        tok = self.peek()
        if (kind and tok[0] != kind) or (value is not None and tok[1] != value):
            raise ValueError(f"Data.lua: expected {value or kind}, got {tok}")
        self.i += 1
        return tok[1]

    def value(self):
        kind, val = self.peek()
        if kind == "sym" and val == "{":
            return self.table()
        if kind in ("str", "num"):
            self.i += 1
            return val
        if kind == "name" and val in ("true", "false", "nil"):
            self.i += 1
            return {"true": True, "false": False, "nil": None}[val]
        raise ValueError(f"Data.lua: unexpected {self.peek()}")

    def table(self):
        self.take("sym", "{")
        arr, obj = [], {}
        while self.peek() != ("sym", "}"):
            kind, val = self.peek()
            if kind == "sym" and val == "[":
                self.take()
                key = self.value()
                self.take("sym", "]")
                self.take("sym", "=")
                obj[key] = self.value()
            elif kind == "name" and self.peek(1) == ("sym", "="):
                self.i += 2
                obj[val] = self.value()
            else:
                arr.append(self.value())
            if self.peek() in (("sym", ","), ("sym", ";")):
                self.i += 1
        self.take("sym", "}")
        # An empty {} is a place with no fields, so a dict.
        return arr if arr and not obj else obj


def read_data_lua(path):
    r = Reader(path.read_text(encoding="utf-8"))
    ns = {}
    while r.peek()[0] is not None:
        if r.peek() == ("name", "ns") and r.peek(1) == ("sym", "."):
            r.i += 2
            name = r.take("name")
            r.take("sym", "=")
            ns[name] = r.value()
        else:
            r.i += 1
    return ns


# --- Building the site data ---------------------------------------------------------------
def resolve(z, here):
    """Core.lua's Resolve, with the default settings. Returns (o, s, n, c, own)."""
    o, s, n, c = z.get("o", 0), z.get("s", 0), z.get("n", 0), 0
    own = False
    if here is not None:
        if DEFAULTS["zoneMusic"] or (DEFAULTS["uncategorized"] and not here.get("c")):
            if "o" in here:
                o, s = here["o"], 0
            if here.get("s"):
                s = here["s"]
            if here.get("n"):
                n = here["n"]
            own = any(k in here for k in ("o", "s", "n"))
        elif "o" in here or here.get("s") or here.get("n"):
            o, s, n = here.get("o", 0), here.get("s", 0), here.get("n", 0)
            own = True
        if here.get("c"):
            c = here["c"]
    if not DEFAULTS["suggestions"]:
        s = 0
    if not DEFAULTS["categories"]:
        c = 0
    return o, s, n, c, own


def main():
    ns = read_data_lua(ROOT / "Data" / "Data.lua")
    info = json.loads((ROOT / "Data" / "TesterInfo.json").read_text(encoding="utf-8"))

    wago = {}
    with open(ROOT / "setup" / "manifest.tsv", encoding="utf-8") as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            path, _size, source = line.rstrip("\n").split("\t")
            wago[path] = source
    names = {}
    with open(ROOT / "mappings" / "listfile_music.csv", encoding="utf-8") as f:
        for row in csv.reader(f, delimiter=";"):
            if len(row) >= 2:
                names[row[0]] = row[1]

    tracks, track_index = [], {}

    def track(key, name, seconds, source):
        if key not in track_index:
            t = {"name": name, "sec": seconds}
            if source.startswith("wago:"):
                t["id"] = int(source[5:])
            elif source:
                t["url"] = source
            track_index[key] = len(tracks)
            tracks.append(t)
        return track_index[key]

    retail = [(p, sec) for p, sec in ns["Tracks"]]
    lists, native_lists = ns["Lists"], ns["NativeLists"]

    def retail_list(i):
        return [retail[t - 1] for t in lists[i - 1]] if i else []

    def native_list(i):
        return native_lists[i - 1] if i else []

    wt = info.get("walkthrough", {})
    wt_sets, wt_files = wt.get("sets", {}), wt.get("files", {})

    def from_walkthrough(entries, path):
        """The expansion whose walkthrough mapped this track here, if one did: a suggestions.csv
        row naming a set decided "map" in mapping/walkthrough.csv, or a file: row (recorded
        under the file's folder) picking a file from such a set."""
        for set_name, _note in entries:
            if set_name in wt_sets:
                return wt_sets[set_name]
            if set_name == path.split("/")[0] and path in wt_files:
                return wt_files[path]
        return ""

    categories = ns["Categories"]
    cat_why = {name: c.get("why", {}) for name, c in info.get("categories", {}).items()}

    def why_of(entries):
        # Several sets can give a track the same note; show each note once.
        return "; ".join(dict.fromkeys(note for _set, note in entries if note)) if entries else ""

    notes, note_index = [], {}

    def note(text):
        # The same notes repeat across many places, so they're stored once.
        if text not in note_index:
            note_index[text] = len(notes)
            notes.append(text)
        return note_index[text]

    places = []
    for zone in sorted(ns["Zones"]):
        z = ns["Zones"][zone]
        subs = z.get("subs", {})
        for sub in [""] + sorted(subs):
            here = subs[sub] if sub else None
            key = f"{zone} | {sub}" if sub else zone
            pinfo = info["places"].get(key, {})
            zinfo = info["places"].get(zone, {})
            o, s, n, c, own = resolve(z, here)
            # Lists that came from the zone, not the subzone itself.
            from_zone = set()
            if here is not None:
                if o and o == z.get("o", 0) and "o" not in here:
                    from_zone.add("o")
                if s and s == z.get("s", 0) and not here.get("s") and "o" not in here:
                    from_zone.add("s")
                if n and n == z.get("n", 0) and not here.get("n"):
                    from_zone.add("n")
            rows = []
            for kind, items in (("Retail", retail_list(o)), ("AI", retail_list(s))):
                src = "o" if kind == "Retail" else "s"
                info_src = zinfo if src in from_zone else pinfo
                for path, sec in items:
                    if kind == "Retail":
                        why = info_src.get("retail_set", "")
                        why = f"Retail plays it here ({why})" if why else ""
                    else:
                        why = why_of(info_src.get("suggested_why", {}).get(path))
                    label = "Warcraft 3" if path.startswith("warcraft3/") else kind
                    # Notes in suggestions.csv say "user's pick" etc. when the author chose the
                    # track rather than the AI. On the site that reads as the author.
                    if kind == "AI" and USER_NOTE.search(why):
                        label = "Hand-picked" if label == "AI" else label
                        why = USER_NOTE.sub(lambda m: "Author" if m.group(0)[0] == "U" else "author", why)
                    row = [track(path, path, sec, wago.get(path, "")), label, note(why), int(src in from_zone)]
                    exp = kind == "AI" and from_walkthrough(info_src.get("suggested_why", {}).get(path, []), path)
                    if exp:
                        row.append(EXPANSIONS.get(exp, exp.title()))
                    rows.append(row)
            for fid in native_list(n):
                fid = str(fid)
                set_name = (zinfo if "n" in from_zone else pinfo).get("forever_set", "")
                path = names.get(fid, f"file {fid}").removeprefix("sound/music/")
                rows.append([track(f"n{fid}", path, ns["Native"].get(int(fid), 0), f"wago:{fid}"),
                             "Forever", note(f"Forever's own music ({set_name})" if set_name else "Forever's own music"),
                             int("n" in from_zone)])
            cat_name = ""
            if c:
                cat = categories[c - 1]
                cat_name = cat["name"]
                for path, sec in retail_list(cat["list"]):
                    rows.append([track(path, path, sec, wago.get(path, "")), "Category",
                                 note(why_of(cat_why.get(cat_name, {}).get(path)) or f"{cat_name} category"), 0])
            place = {"zone": zone, "tracks": rows}
            if sub:
                place["sub"] = sub
                if not own:
                    place["zoneMusic"] = True
            if cat_name:
                place["category"] = cat_name
            if not sub and z.get("type"):
                place["type"] = z["type"]
            if pinfo.get("same_as_zone"):
                place["sameAsZone"] = True
            places.append(place)

    OUT.parent.mkdir(exist_ok=True)
    data = {"tracks": tracks, "notes": notes, "places": places,
            "categories": [c["name"] for c in categories]}
    # A script rather than JSON, so index.html also works opened straight from disk, where fetch is blocked.
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    OUT.write_text(f"window.RM_DATA={payload};\n", encoding="utf-8")
    zones = sum(1 for p in places if "sub" not in p)
    print(f"site/data.js: {zones} zones, {len(places) - zones} subzones, {len(tracks)} tracks")


if __name__ == "__main__":
    main()
