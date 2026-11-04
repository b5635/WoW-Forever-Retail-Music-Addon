"""Builds RetailMusic's mapping from the cached tables in mappings/.

For every place in WoW Forever this works out:
  native     Forever's own tracks there (played by file ID), plus any set from
             mapping/aliases.csv
  official   tracks retail plays in the same place that Forever doesn't have,
             and that exist in music/
  suggested  tracks from mapping/suggestions.csv
  category   for a subzone with its own music: its group from mapping/categories.csv,
             by the Forever tracks it plays. Zones have none.

Used by build_data.py (writes the addon's Lua) and mapping_report.py (writes the
readable reports). Reads only; never downloads.
"""
import collections
import csv
import difflib
import pathlib
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent


def env_setting(name):
    """A value from .env at the project's root, or None."""
    try:
        lines = (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return None
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and key.strip() == name:
            return value.strip().strip('"') or None
    return None


def music_folder():
    """RM_MUSIC_DIR from .env: the game's sound/music folder. Stops if it isn't set or isn't there."""
    value = env_setting("RM_MUSIC_DIR")
    if not value:
        raise SystemExit("RM_MUSIC_DIR isn't set. Copy .env.example to .env and set it.")
    folder = pathlib.Path(value)
    if not folder.is_dir():
        raise SystemExit(f"RM_MUSIC_DIR in .env isn't a folder: {folder}")
    return folder


MAPPINGS = ROOT / "mappings"
MUSIC = music_folder()
CONFIG = ROOT / "mapping"
REPORTS = ROOT / "reports"

csv.field_size_limit(10**9)

# Music Forever already has under another file name: same-named sets from these
# folders hold the same tunes, so they add nothing.
CLASSIC_FOLDERS = ("zonemusic", "citymusic", "musical moments")
SKIP_NAME = re.compile(r"unused|^\*\*\*|delete me|gm island|\(copy\)|do not use", re.I)
NOT_AMBIENT = re.compile(r"battle|combat|boss|pvp|arena|flashback|scenario", re.I)
MIN_SECONDS = 15        # shorter files are stingers, not music to walk to
NATIVE_FALLBACK = 180   # seconds, for a Forever track of unknown length
LOCAL_FILES = "file:"   # in suggestions.csv: match files in music/ instead of retail's sets


def table(build, name):
    with open(MAPPINGS / build / f"{name}.csv", encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


def config(name):
    path = CONFIG / name
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [
            row for row in csv.DictReader(line for line in f if not line.startswith("#"))
        ]


UNCHECKED = CONFIG / "unchecked.csv"
UNCHECKED_HEADER = """\
# Tracks unticked in the music tester: they stay listed there, but don't play.
# The tester writes this file; editing it by hand works too. Delete a row to tick a track again.
# After changing this file by hand, run tools\\mapping.bat and /reload in game.
#
# type      where                                    track
# category  a category's name                        a file under music\\
# place     "Zone", or "Zone | Subzone"              a file under music\\, or a Forever file ID
"""


def read_unchecked():
    """{(type, where, track): note}"""
    return {
        (row["type"].strip(), row["where"].strip(), row["track"].strip()): (row.get("note") or "").strip()
        for row in config(UNCHECKED.name)
    }


def write_unchecked(entries):
    """Replaces the file in one step, so a build running now reads the old or the new one."""
    temp = UNCHECKED.with_suffix(".tmp")
    with open(temp, "w", encoding="utf-8", newline="") as f:
        f.write(UNCHECKED_HEADER)
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["type", "where", "track", "note"])
        for key in sorted(entries):
            w.writerow([*key, entries[key]])
    temp.replace(UNCHECKED)


SAME_AS_ZONE = CONFIG / "same_as_zone.csv"
SAME_AS_ZONE_HEADER = """\
# Subzones ticked "Same as zone" in the music tester: they play their zone's lists, plus their category.
# Only a subzone with exactly its zone's Forever tracks can be one. Its own additions stay in the
# other CSVs and come back when it's unticked.
# The tester writes this file; editing it by hand works too. After that, run tools\\mapping.bat and /reload in game.
"""


def read_same_as_zone():
    """{"Zone | Subzone"}"""
    return {row["where"].strip() for row in config(SAME_AS_ZONE.name)}


def write_same_as_zone(places):
    """Replaces the file in one step, so a build running now reads the old or the new one."""
    temp = SAME_AS_ZONE.with_suffix(".tmp")
    with open(temp, "w", encoding="utf-8", newline="") as f:
        f.write(SAME_AS_ZONE_HEADER)
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["where"])
        for where in sorted(places):
            w.writerow([where])
    temp.replace(SAME_AS_ZONE)


def place_where(zone, sub):
    return f"{zone} | {sub}" if sub else zone


def add_reason(reasons, track, reason):
    """Keeps one line per set a track came from."""
    if reason not in reasons.setdefault(track, []):
        reasons[track].append(reason)


def norm_track(name):
    """dayforest01 and mus_c_day_forest_1 both become dayforest1."""
    name = name.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    name = re.sub(r"^mus_c_", "", name)
    name = re.sub(r"[^a-z0-9]", "", name)
    return re.sub(r"0+(\d)", r"\1", name)


def tune(name):
    """As norm_track, and mystery05-zone counts as mus_c_mystery_5: Forever's copy of it."""
    return re.sub(r"zone$", "", norm_track(name))


def norm_place(name):
    return re.sub(r"\[unused\]|unused|\(.*?\)|[^a-z ]", "", name.lower()).strip()


def same_place(a, b):
    a, b = norm_place(a), norm_place(b)
    return a == b or a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() >= 0.72


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    ).stdout.strip()
    try:
        return round(float(out))
    except ValueError:
        return 0


def local_durations(local):
    """{relative path: seconds}, cached by file size in durations.csv."""
    cache_path = MAPPINGS / "durations.csv"
    cache = {}
    if cache_path.exists():
        with open(cache_path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                cache[row["path"]] = (int(row["size"]), int(row["seconds"]))
    result, todo = {}, []
    for rel in local.values():
        size = (MUSIC / rel).stat().st_size
        hit = cache.get(rel)
        if hit and hit[0] == size:
            result[rel] = hit[1]
        else:
            todo.append((rel, size))
    if todo:
        print(f"measuring {len(todo)} tracks with ffprobe...")
        with ThreadPoolExecutor(8) as pool:
            seconds = pool.map(lambda item: probe(MUSIC / item[0]), todo)
            for (rel, size), sec in zip(todo, seconds):
                result[rel] = sec
                cache[rel] = (size, sec)
        with open(cache_path, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["path", "size", "seconds"])
            for rel, (size, sec) in sorted(cache.items()):
                w.writerow([rel, size, sec])
    return result


def forever_durations():
    path = MAPPINGS / "forever_durations.csv"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {row["fdid"]: int(row["seconds"]) for row in csv.DictReader(f)}


class Build:
    """One game build's tables: which files each music set holds."""

    def __init__(self, label, fd):
        self.kits = collections.defaultdict(set)
        for r in table(label, "SoundKitEntry"):
            if r["FileDataID"] in fd:
                self.kits[r["SoundKitID"]].add(r["FileDataID"])
        self.zm = {r["ID"]: r for r in table(label, "ZoneMusic")}
        self.areas = {r["ID"]: r for r in table(label, "AreaTable")}
        self.wmo = list(table(label, "WMOAreaTable"))

    def setname(self, zid):
        return self.zm.get(zid, {}).get("SetName", "")

    def files(self, zid):
        z = self.zm.get(zid)
        if not z:
            return set()
        return self.kits.get(z["Sounds_0"], set()) | self.kits.get(z["Sounds_1"], set())

    def root(self, aid):
        seen = set()
        a = self.areas.get(aid)
        while a and a["ParentAreaID"] != "0" and a["ID"] not in seen:
            seen.add(a["ID"])
            parent = self.areas.get(a["ParentAreaID"])
            if not parent:
                break
            a = parent
        return a


class Mapping:
    def __init__(self):
        self.fd = {}
        with open(MAPPINGS / "listfile_music.csv", encoding="utf-8") as f:
            for line in f:
                i, _, p = line.strip().partition(";")
                self.fd[i] = p
        self.local = {}
        for path in MUSIC.rglob("*"):
            if path.is_file() and path.suffix.lower() in (".mp3", ".ogg"):
                self.local[path.name.lower()] = path.relative_to(MUSIC).as_posix()
        self.seconds = local_durations(self.local)
        self.native_seconds = forever_durations()

        self.R = Build("retail", self.fd)
        self.F = Build("forever", self.fd)

        self.excl_sets, self.excl_tracks, self.excl_places = set(), set(), set()
        self.no_category = set()
        for row in config("overrides.csv"):
            action, value = row["action"].strip(), row["value"].strip()
            if action == "exclude_set":
                self.excl_sets.add(value.lower())
            elif action == "exclude_track":
                self.excl_tracks.add(value.lower())
            elif action == "exclude_place":
                self.excl_places.add(value.lower())
            elif action == "no_category":
                self.no_category.add(value.lower())

        self.places = {}       # (zone, sub) -> place dict; sub "" is the zone itself
        self.categories = {}   # name -> {"name", "sets", "retail_sets", "tracks"}
        self.warnings = []
        self._areas()
        self._interiors()
        self._aliases()
        self._suggestions()
        self._categories()
        self._keep_zone_music()
        self._find_same_as_zone()
        self._unchecked()
        self._same_as_zone()

    # ---- tracks ---------------------------------------------------------------
    def usable(self, fdid):
        """Path in music/ for a retail file, or None."""
        p = self.fd.get(fdid)
        if not p:
            return None
        rel = self.local.get(p.rsplit("/", 1)[-1])
        if not rel or rel.rsplit("/", 1)[-1].lower() in self.excl_tracks:
            return None
        return rel if self.seconds.get(rel, 0) >= MIN_SECONDS else None

    def additions(self, rzid, fzid):
        """Retail tracks in a retail set that Forever's set for the place doesn't have."""
        rset = self.R.setname(rzid)
        if not rset or rset.lower() in self.excl_sets:
            return []
        same = rset == self.F.setname(fzid)
        known = {norm_track(self.fd[f]) for f in self.F.files(fzid)}
        out = set()
        for f in self.R.files(rzid):
            rel = self.usable(f)
            if not rel or norm_track(rel) in known:
                continue
            if same and rel.split("/")[0] in CLASSIC_FOLDERS:
                continue
            out.add(rel)
        return sorted(out)

    def native(self, fzid):
        return sorted(self.F.files(fzid), key=int)

    def native_length(self, fdid):
        return self.native_seconds.get(fdid, NATIVE_FALLBACK)

    # ---- places ---------------------------------------------------------------
    def _place(self, zone, sub, map_id):
        key = (zone, sub)
        return self.places.setdefault(key, {
            "zone": zone, "sub": sub, "map": map_id, "fset": "", "rset": "", "native": [],
            "official": [], "suggested": [], "explicit": False, "source": "", "note": "",
            "category": "",
        })

    def _retail_row(self, a):
        """The retail area for a Forever area: same ID unless the ID now means another place."""
        ra = self.R.areas.get(a["ID"])
        if ra and same_place(a["AreaName_lang"], ra["AreaName_lang"]):
            return ra, ""
        for cand in self.R.areas.values():
            if cand["ContinentID"] == a["ContinentID"] and cand["AreaName_lang"].lower() == a["AreaName_lang"].lower():
                return cand, ""
        if ra:
            return None, f"area ID now means {ra['AreaName_lang']} in retail: not used"
        return None, "no retail area"

    def _areas(self):
        for aid, a in self.F.areas.items():
            name = a["AreaName_lang"]
            if SKIP_NAME.search(name):
                continue
            root = self.F.root(aid)
            if not root or SKIP_NAME.search(root["AreaName_lang"]):
                continue
            zone = root["AreaName_lang"]
            sub = "" if root is a or name == zone else name
            ra, note = self._retail_row(a)
            rzid = ra["ZoneMusic"] if ra else "0"
            fzid = a["ZoneMusic"]
            place = self._place(zone, sub, a["ContinentID"])
            rset, fset = self.R.setname(rzid), self.F.setname(fzid)
            if note and not place["note"]:
                place["note"] = note
            if not (rset or fset) or place["explicit"]:
                continue
            self._fill(place, rzid, fzid, "area")

    def _fill(self, place, rzid, fzid, source):
        place["explicit"] = True
        place["source"] = source
        place["fset"] = self.F.setname(fzid)
        place["rset"] = self.R.setname(rzid)
        place["native"] = self.native(fzid)
        place["official"] = self.additions(rzid, fzid)

    def _interiors(self):
        """Named indoor areas (WMOs) get music of their own, like the Great Forge."""
        retail = {(r["WMOID"], r["NameSetID"], r["WMOGroupID"]): r for r in self.R.wmo}
        votes = collections.defaultdict(collections.Counter)
        zone_votes = collections.defaultdict(collections.Counter)
        maps = {}
        for r in self.F.wmo:
            rr = retail.get((r["WMOID"], r["NameSetID"], r["WMOGroupID"]))
            rzid = rr["ZoneMusic"] if rr else "0"
            fzid = r["ZoneMusic"]
            if rzid == "0" and fzid == "0":
                continue
            area = self.F.areas.get(r["AreaTableID"])
            root = self.F.root(r["AreaTableID"]) if area else None
            if not root or SKIP_NAME.search(root["AreaName_lang"]):
                continue
            zone = root["AreaName_lang"]
            sub = r["AreaName_lang"] or area["AreaName_lang"]
            if SKIP_NAME.search(sub):
                continue
            sub = "" if sub == zone else sub
            maps[zone] = root["ContinentID"]
            votes[(zone, sub)][(rzid, fzid)] += 1
            zone_votes[zone][(rzid, fzid)] += 1
        for (zone, sub), count in votes.items():
            place = self.places.get((zone, sub))
            if place and place["explicit"]:
                continue
            rzid, fzid = count.most_common(1)[0][0]
            self._fill(self._place(zone, sub, maps[zone]), rzid, fzid, "interior")
        # Cities built as one big interior (Ironforge, Undercity) have no zone row.
        for zone, count in zone_votes.items():
            place = self.places.get((zone, ""))
            if place and place["explicit"]:
                continue
            rzid, fzid = count.most_common(1)[0][0]
            self._fill(self._place(zone, "", maps[zone]), rzid, fzid, "interior")
        for key in [k for k in self.places if " | ".join(k).lower() in self.excl_places]:
            p = self.places[key]
            p["official"], p["note"] = [], "excluded in overrides.csv"

    def _retail_sets(self):
        """{retail set name: its files}"""
        files_of = collections.defaultdict(set)
        for z in self.R.zm.values():
            files_of[z["SetName"]] |= self.R.files(z["ID"])
        return files_of

    def _forever_sets(self):
        """{Forever set name: its files}"""
        files_of = collections.defaultdict(set)
        for z in self.F.zm.values():
            files_of[z["SetName"]] |= self.F.files(z["ID"])
        return files_of

    def _aliases(self):
        """A place also counts as having a Forever set from aliases.csv. Before suggestions,
        which skip the tunes it brings."""
        files_of = self._forever_sets()
        for row in config("aliases.csv"):
            if (row.get("enabled") or "1").strip() in ("0", "no", "false"):
                continue
            zone, sub = row["zone"].strip(), (row.get("subzone") or "").strip()
            name = row["forever_set"].strip()
            where = place_where(zone, sub)
            if name not in files_of:
                self.warnings.append(f"aliases.csv: no Forever set called {name!r}")
                continue
            place = self.places.get((zone, sub))
            if place is None:
                base = self.places.get((zone, ""))
                if base is None:
                    self.warnings.append(f"aliases.csv: no zone called {zone!r}")
                    continue
                place = self._place(zone, sub, base["map"])
                place["source"] = "alias"
                place["note"] = "subzone added by aliases.csv"
            note = (row.get("note") or "").strip()
            if not note:
                self.warnings.append(f"aliases.csv: {where} has no note")
            files = files_of[name]
            place["native"] = sorted(set(place["native"]) | files, key=int)
            place.setdefault("alias_sets", []).append(name)
            why = place.setdefault("alias_why", {})
            for f in files:
                why.setdefault(f, f"Alias of {name}: {note or 'N/A'}")
            known = place.setdefault("alias_tunes", set())
            known.update(tune(self.fd[f]) for f in files)
            place["official"] = [t for t in place["official"] if tune(t) not in known]

    def _suggestions(self):
        files_of = self._retail_sets()
        names = set(files_of)
        zones = {k[0] for k in self.places}
        for row in config("suggestions.csv"):
            if (row.get("enabled") or "1").strip() in ("0", "no", "false"):
                continue
            zone, sub = row["zone"].strip(), (row.get("subzone") or "").strip()
            if zone not in zones:
                self.warnings.append(f"suggestions.csv: no zone called {zone!r}")
                continue
            value = row["retail_set"].strip()
            if value.lower().startswith(LOCAL_FILES):
                found = self._local_files(value[len(LOCAL_FILES):])
            else:
                pattern = re.compile(value, re.I)
                hits = [n for n in names if pattern.search(n) and not NOT_AMBIENT.search(n) and n.lower() not in self.excl_sets]
                found = {n: {self.usable(f) for f in files_of[n]} - {None} for n in hits}
            tracks = set().union(*found.values())
            if not tracks:
                self.warnings.append(f"suggestions.csv: {row['retail_set']!r} found no tracks in music/")
                continue
            place = self.places.get((zone, sub))
            if place is None:
                base = self.places.get((zone, ""))
                place = self._place(zone, sub, base["map"] if base else "")
                place["note"] = "subzone added by suggestions.csv"
            known = place.get("alias_tunes", ())
            tracks = {t for t in tracks if tune(t) not in known}
            if value.lower().startswith(LOCAL_FILES) and sub and not (place["official"] or place["native"] or place["suggested"]):
                place["keep_zone"] = True
            place["suggested"] = sorted(set(place["suggested"]) | (tracks - set(place["official"])))
            place["suggest_sets"] = sorted(set(place.get("suggest_sets", [])) | set(found))
            why = place.setdefault("suggest_why", {})
            note = (row.get("note") or "").strip()
            for n, rels in found.items():
                for rel in rels & tracks:
                    add_reason(why, rel, (n, note))

    def _keep_zone_music(self):
        """A subzone with no music but a file: row adds to its zone's music, rather than
        looping that row's few tracks. After categories: this doesn't join the zone's category."""
        for place in self.places.values():
            zone = self.places.get((place["zone"], "")) if place.get("keep_zone") else None
            if not zone:
                continue
            for field in ("official", "native", "fset", "rset"):
                place[field] = zone[field]
            for field in ("alias_sets", "alias_why"):
                if field in zone:
                    place[field] = zone[field]
            place["suggested"] =sorted(set(place["suggested"]) | (set(zone["suggested"]) - set(zone["official"])))
            place["suggest_sets"] = sorted(set(place.get("suggest_sets", [])) | set(zone.get("suggest_sets", [])))
            why = place.setdefault("suggest_why", {})
            for rel, reasons in zone.get("suggest_why", {}).items():
                for reason in reasons:
                    add_reason(why, rel, reason)
            place["note"] = "adds to its zone's music"

    def _local_files(self, pattern):
        """{folder in music/: its files matching the pattern}, for music that isn't in retail's tables."""
        pattern = re.compile(pattern, re.I)
        found = collections.defaultdict(set)
        for name, rel in self.local.items():
            if pattern.search(rel) and name not in self.excl_tracks and self.seconds.get(rel, 0) >= MIN_SECONDS:
                found[rel.rsplit("/", 1)[0]].add(rel)
        return found

    def _categories(self):
        """Groups of places that play the same Forever tracks, and retail music for each."""
        retail_files = self._retail_sets()
        forever_files = self._forever_sets()

        for row in config("categories.csv"):
            if (row.get("enabled") or "1").strip() in ("0", "no", "false"):
                continue
            name, kind, value = row["category"].strip(), row["type"].strip(), row["value"].strip()
            group = self.categories.setdefault(
                name, {"name": name, "sets": [], "retail_sets": set(), "tracks": set(), "why": {}, "unchecked": []}
            )
            if kind == "forever_set":
                if value in forever_files:
                    group["sets"].append(value)
                else:
                    self.warnings.append(f"categories.csv: no Forever set called {value!r}")
            elif kind == "retail_set":
                pattern = re.compile(value, re.I)
                hits = [n for n in retail_files if pattern.search(n) and not NOT_AMBIENT.search(n)
                        and n.lower() not in self.excl_sets]
                tracks = {self.usable(f) for n in hits for f in retail_files[n]} - {None}
                if not tracks:
                    self.warnings.append(f"categories.csv: {value!r} found no tracks in music/")
                group["retail_sets"].update(hits)
                group["tracks"] |= tracks
                note = (row.get("note") or "").strip()
                for n in hits:
                    for f in retail_files[n]:
                        rel = self.usable(f)
                        if rel:
                            add_reason(group["why"], rel, (n, note))
            elif kind == "file":
                found = self._local_files(value)
                if not found:
                    self.warnings.append(f"categories.csv: {value!r} found no tracks in music/")
                note = (row.get("note") or "").strip()
                for folder, rels in found.items():
                    group["tracks"] |= rels
                    for rel in rels:
                        add_reason(group["why"], rel, (folder, note))
            else:
                self.warnings.append(f"categories.csv: unknown type {kind!r}")

        category_of_set = {}
        for name, group in list(self.categories.items()):
            # Tunes the group's places already have, under any file name.
            known = {tune(self.fd[f]) for s in group["sets"] for f in forever_files[s]}
            group["tracks"] = sorted(t for t in group["tracks"] if tune(t) not in known)
            if not group["tracks"]:
                self.warnings.append(f"categories.csv: {name} has no tracks, so it's left out")
                del self.categories[name]
                continue
            for s in group["sets"]:
                if s in category_of_set:
                    self.warnings.append(f"categories.csv: {s!r} is in {category_of_set[s]} and {name}")
                category_of_set.setdefault(s, name)

        for place in self.places.values():
            label = " | ".join((place["zone"], place["sub"])).lower()
            if place["sub"] and place["zone"].lower() not in self.no_category and label not in self.no_category:
                place["category"] = category_of_set.get(place["fset"], "")

    def _unchecked(self):
        """Takes the tracks unticked in the tester out of their lists, and remembers them."""
        for (kind, where, track) in read_unchecked():
            found = False
            if kind == "category":
                group = self.categories.get(where)
                if group and track in group["tracks"]:
                    group["tracks"].remove(track)
                    group["unchecked"].append(track)
                    found = True
            elif kind == "place":
                zone, _, sub = (part.strip() for part in where.partition("|"))
                place = self.places.get((zone, sub))
                for field in ("official", "suggested", "native") if place else ():
                    if track in place[field]:
                        place[field].remove(track)
                        place.setdefault("unchecked", {}).setdefault(field, []).append(track)
                        found = True
            else:
                self.warnings.append(f"unchecked.csv: unknown type {kind!r}")
                continue
            if not found:
                self.warnings.append(f"unchecked.csv: {where!r} has no track {track!r}")
        for place in self.places.values():
            if place.get("keep_zone"):
                zone = self.places[(place["zone"], "")].get("unchecked", {})
                for field, tracks in zone.items():
                    place[field] = [t for t in place[field] if t not in tracks]

    def _find_same_as_zone(self):
        """Subzones with exactly their zone's Forever tracks. Before unticks, so unticking
        a track doesn't change the answer."""
        for place in self.places.values():
            zone = self.places.get((place["zone"], "")) if place["sub"] else None
            if zone and place["native"] and not place.get("keep_zone") and set(place["native"]) == set(zone["native"]):
                place["can_match_zone"] = True

    def _same_as_zone(self):
        """Empties the lists of subzones ticked "Same as zone", so they use their zone's. Last,
        so that unticks recorded for their own lists still find their tracks. The category stays."""
        for where in read_same_as_zone():
            zone, _, sub = (part.strip() for part in where.partition("|"))
            place = self.places.get((zone, sub))
            if not place or not place.get("can_match_zone"):
                self.warnings.append(f"same_as_zone.csv: {where!r} doesn't have its zone's Forever tracks, so it's ignored")
                continue
            place["same_as_zone"] = True
            place["explicit"] = False
            place["official"], place["suggested"], place["native"] = [], [], []
            place.pop("unchecked", None)
            place.pop("suggest_sets", None)

    # ---- how it got there -------------------------------------------------------
    def mapped(self, place):
        """Retail: Blizzard's own table puts it here. AI: a pick made for this addon."""
        kinds = []
        unchecked = place.get("unchecked", {})
        if place["official"] or unchecked.get("official"):
            kinds.append("Retail")
        if place["suggested"] or unchecked.get("suggested") or place["category"]:
            kinds.append("AI")
        return "; ".join(kinds)

    # ---- what a place is, for the reports ---------------------------------------
    def forever_sets(self, place):
        """The place's own Forever set and any aliased ones, for display."""
        return " + ".join(s for s in (place["fset"], *place.get("alias_sets", [])) if s)

    def status(self, place):
        if place.get("same_as_zone"):
            return "same as zone"
        if place["official"] and place["suggested"]:
            return "official+suggested"
        if place["official"]:
            return "official"
        if place["suggested"]:
            return "suggested"
        if place["rset"] and place["rset"].lower() in self.excl_sets:
            return "excluded"
        if place["rset"] and place["rset"] == place["fset"]:
            return "same as Forever"
        if place["rset"]:
            return "same tunes as Forever"
        if place["fset"]:
            return "Forever only"
        return "inherits"
