#!/usr/bin/env python3
"""Steps through a retail expansion's music, one zone or instance at a time. Offline.

  walkthrough.py expansions                     counts per expansion, and sets it can't place
  walkthrough.py list <exp>                     numbered stops, grouped by retail zone
  walkthrough.py next <exp> [--tracks]          the first stop with undecided sets
  walkthrough.py stop <exp> <n> [--tracks]      one stop; also writes .walkthrough/<exp>.html to listen with
  walkthrough.py decide <exp> <set> <map|skip|later> [note]

A zone set's stop is the retail zone that plays it in AreaTable/WMOAreaTable, preferring the zone most
sets with its name prefix agree on, since retail reuses sets elsewhere. A set no place uses falls back to that
same zone. Dungeons and raids stay grouped by instance name. Set names alone are unreliable.

Reads reports/retail_set_files.csv and retail_set_places.csv, so run tools/mapping.bat first. Progress is in mapping/walkthrough.csv.
"""
import collections
import csv
import html
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import rm_mapping as rm  # noqa: E402

PROGRESS = rm.CONFIG / "walkthrough.csv"
PAGES = rm.ROOT / ".walkthrough"
HEADER = ["expansion", "retail_set", "decision", "note"]
DECISIONS = ("map", "skip", "later")

BY_MAJOR = {4: "cataclysm", 5: "pandaria", 6: "draenor", 7: "legion", 8: "bfa", 9: "shadowlands",
            10: "dragonflight", 11: "warwithin", 12: "midnight"}
BY_FOLDER = {"cataclysm": "cataclysm", "pandaria": "pandaria", "draenor": "draenor", "legion": "legion",
             "battleforazeroth": "bfa", "shadowlands": "shadowlands", "dragonflight": "dragonflight",
             "warwithin": "warwithin", "midnight": "midnight", "zonemusic": "older", "citymusic": "older",
             "musical moments": "older", "event": "older", "worldevents": "older"}
PLACES = {}
KIND_ORDER = ("zone", "dungeon", "delve", "raid", "other")
KINDS = {"zone": "zone", "dgn": "dungeon", "dungeon": "dungeon", "delve": "delve", "raid": "raid"}
NAME = re.compile(r"^([A-Za-z]+)(?:[ _-]+(\d{2,4}(?:\.\d+)?)(?![A-Za-z0-9]))?[ _-]*(.*)$")


def major(version):
    """12.0 -> 12, 1015 -> 10, 735 -> 7, 70 -> 7."""
    if "." in version:
        return int(version.split(".")[0])
    return int(version[:2]) if version[:2] in ("10", "11", "12") and len(version) > 2 else int(version[0])


def parse(name, files):
    """(expansion or None, kind, stop name) for a set."""
    m = NAME.match(name)
    prefix, version, rest = (m.group(1).lower(), m.group(2), m.group(3)) if m else ("", None, name)
    kind = KINDS.get(prefix, "other")
    expansion = None
    if version:
        number = major(version)
        expansion = BY_MAJOR.get(number, "older" if number < 4 else None)
    if not expansion:
        folders = collections.Counter(BY_FOLDER.get(f.split("/")[0]) for f in files)
        folders.pop(None, None)
        expansion = folders.most_common(1)[0][0] if folders else None
    if kind == "other":
        rest = name
    rest = rest.strip(" -_")
    inner = re.match(r"(dgn|dungeon|raid)[ _-]+(.+)", rest, re.I)    # Zone-70-DGN-BlackRook
    if inner and kind == "zone":
        kind, rest = KINDS[inner.group(1).lower()], inner.group(2)
    stop = rest.split(" - ")[0].strip() if " - " in rest else re.split(r"[-_ ]", rest)[0]
    return expansion, kind, stop or name


def squash(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def read_places():
    """{set: {zone: [place names]}} from retail's tables."""
    path = rm.REPORTS / "retail_set_places.csv"
    if not path.exists():
        raise SystemExit("reports/retail_set_places.csv is missing. Run tools\\mapping.bat first.")
    places = collections.defaultdict(lambda: collections.defaultdict(list))
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            places[row["retail_set"]][row["zone"]].append(row["place"])
    return places


def main_zone(zones):
    """The zone holding most of a set's places; ties go alphabetically."""
    return min(zones, key=lambda z: (-len(zones[z]), z))


def places_text(name):
    zones = PLACES.get(name)
    if not zones:
        return "no retail place"
    return " | ".join(f"{z}: {'; '.join(sorted(set(zones[z])))}" for z in sorted(zones, key=lambda z: (z != main_zone(zones), z)))


def load():
    """{expansion: {(kind, stop): {set: [rows]}}}, sets with no expansion, excluded sets."""
    path = rm.REPORTS / "retail_set_files.csv"
    if not path.exists():
        raise SystemExit("reports/retail_set_files.csv is missing. Run tools\\mapping.bat first.")
    sets = collections.defaultdict(list)
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            sets[row["retail_set"]].append(row)
    with open(rm.REPORTS / "retail_sets.csv", encoding="utf-8-sig", newline="") as f:
        excluded = {r["retail_set"] for r in csv.DictReader(f) if r["excluded"] == "True"}
    global PLACES
    PLACES = read_places()
    parsed, votes = {}, collections.defaultdict(collections.Counter)
    for name, rows in sets.items():
        if name.strip():
            expansion, kind, stop = parse(name, [r["file"] for r in rows])
            parsed[name] = expansion, kind, stop
            if name in PLACES:
                votes[expansion, squash(stop)][main_zone(PLACES[name])] += 1
    out, unplaced = collections.defaultdict(lambda: collections.defaultdict(dict)), []
    for name, rows in sets.items():
        if not name.strip():
            continue
        expansion, kind, stop = parsed[name]
        vote = votes[expansion, squash(stop)]
        if kind in ("dungeon", "raid", "delve"):
            pass
        elif name in PLACES:
            zones = PLACES[name]
            stop = min(zones, key=lambda z: (-vote[z], -len(zones[z]), z))
            kind = "zone"
        elif vote:
            stop = vote.most_common(1)[0][0]
            kind = "zone"
        if expansion:
            out[expansion][(kind, stop)][name] = rows
        else:
            unplaced.append(name)
    return out, unplaced, excluded


def read_progress():
    if not PROGRESS.exists():
        return {}
    with open(PROGRESS, encoding="utf-8-sig", newline="") as f:
        return {(r["expansion"], r["retail_set"]): r for r in csv.DictReader(f)}


def stops_of(data, expansion):
    if expansion not in data:
        raise SystemExit(f"No expansion '{expansion}'. Choose from: {', '.join(sorted(data))}")
    return sorted(data[expansion].items(), key=lambda kv: (KIND_ORDER.index(kv[0][0]), kv[0][1].lower()))


def needs_decision(name, excluded):
    return not rm.NOT_AMBIENT.search(name) and name not in excluded


def flag(name, excluded):
    if name in excluded:
        return "excluded"
    return "battle/boss/pvp: not mappable by set" if rm.NOT_AMBIENT.search(name) else ""


def cmd_expansions(data, unplaced, excluded, progress):
    for expansion in sorted(data):
        sets = {n: r for stop in data[expansion].values() for n, r in stop.items()}
        todo = [n for n in sets if needs_decision(n, excluded)]
        done = sum((expansion, n) in progress for n in todo)
        files = {row["file"] for rows in sets.values() for row in rows}
        print(f"{expansion}: {len(data[expansion])} stops, {len(sets)} sets ({len(todo)} to decide, {done} decided), {len(files)} tracks")
    print(f"unplaced sets: {len(unplaced)}" + (f" ({'; '.join(sorted(unplaced)[:40])})" if unplaced else ""))


def cmd_list(data, excluded, progress, expansion):
    for i, ((kind, stop), sets) in enumerate(stops_of(data, expansion), 1):
        todo = [n for n in sets if needs_decision(n, excluded)]
        done = sum((expansion, n) in progress for n in todo)
        files = {row["file"] for rows in sets.values() for row in rows}
        print(f"{i}. {kind}: {stop} | {len(sets)} sets, {len(files)} tracks, decided {done}/{len(todo)}")


def write_page(expansion, number, total, kind, stop, sets, earlier, shared, excluded, progress):
    e = html.escape
    parts = [f"<!DOCTYPE html><meta charset=utf-8><title>{e(stop)}</title><style>"
             "body{font:15px system-ui;max-width:900px;margin:2em auto;padding:0 1em}"
             "h2{font-size:16px;margin:1.6em 0 .2em}.m{color:#777;font-size:13px}"
             ".t{display:flex;align-items:center;gap:.8em;margin:.3em 0}audio{height:32px;flex:none}"
             "</style>",
             f"<h1>{e(stop)}</h1><p class=m>{e(expansion)} {e(kind)}, stop {number} of {total}</p>"]
    for name, rows in sorted(sets.items()):
        decision = progress.get((expansion, name), {}).get("decision", "undecided")
        note = flag(name, excluded)
        parts.append(f"<h2>{e(name)}</h2><p class=m>{e(decision)}{' | ' + e(note) if note else ''}"
                     f" | retail: {e(places_text(name))}</p>")
        for row in rows:
            marks = [row["status"]]
            if row["first_places"]:
                marks.append(row["first_places"])
            if len(shared[row["file"]]) > 1:
                marks.append(f"in {len(shared[row['file']])} sets")
            if row["file"] in earlier:
                marks.append("heard at an earlier stop")
            http_port = os.environ.get("RM_WALKTHROUGH_HTTP_PORT")
            uri = (f"http://localhost:{http_port}/{row['file']}" if http_port
                   else (rm.MUSIC / row["file"]).as_uri())
            parts.append(f"<div class=t><audio controls preload=none src='{e(uri, quote=True)}'></audio>"
                         f"<div>{e(row['file'].rsplit('/', 1)[-1])} ({row['seconds']}s)"
                         f"<div class=m>{e(' | '.join(marks))}</div></div></div>")
    parts.append("<script>document.addEventListener('play',e=>document.querySelectorAll('audio')"
                 ".forEach(a=>{if(a!==e.target)a.pause()}),true)</script>")
    PAGES.mkdir(exist_ok=True)
    page = PAGES / f"{expansion}.html"
    page.write_text("".join(parts), encoding="utf-8")
    return page


def cmd_stop(data, excluded, progress, expansion, number, tracks):
    stops = stops_of(data, expansion)
    if not 1 <= number <= len(stops):
        raise SystemExit(f"Stop must be 1 to {len(stops)}.")
    (kind, stop), sets = stops[number - 1]
    shared, earlier = collections.defaultdict(set), set()
    for i, (_, other) in enumerate(stops):
        for name, rows in other.items():
            for row in rows:
                shared[row["file"]].add(name)
                if i < number - 1:
                    earlier.add(row["file"])
    page = write_page(expansion, number, len(stops), kind, stop, sets, earlier, shared, excluded, progress)
    print(f"Stop {number}/{len(stops)}: {kind}: {stop}\nPage: {page.as_uri()}")
    for name, rows in sorted(sets.items()):
        used = sum(r["status"] != "unused" for r in rows)
        decision = progress.get((expansion, name), {}).get("decision", "undecided")
        note = flag(name, excluded)
        print(f"- {name} | {decision} | {len(rows)} tracks, {used} used{' | ' + note if note else ''} | retail: {places_text(name)}")
        if tracks:
            for row in rows:
                print(f"    {row['file']} {row['seconds']}s {row['status']} {row['first_places']}")


def cmd_next(data, excluded, progress, expansion, tracks):
    for i, (_, sets) in enumerate(stops_of(data, expansion), 1):
        if any(needs_decision(n, excluded) and (expansion, n) not in progress for n in sets):
            return cmd_stop(data, excluded, progress, expansion, i, tracks)
    print(f"Every set in {expansion} is decided.")


def cmd_decide(data, progress, expansion, name, decision, note):
    if decision not in DECISIONS:
        raise SystemExit(f"Decision must be one of: {', '.join(DECISIONS)}")
    stops_of(data, expansion)
    if not any(name in sets for sets in data[expansion].values()):
        raise SystemExit(f"No set named '{name}' in {expansion}.")
    progress[(expansion, name)] = dict(zip(HEADER, (expansion, name, decision, note)))
    with open(PROGRESS, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, HEADER)
        w.writeheader()
        w.writerows(row for _, row in sorted(progress.items()))
    print(f"{name}: {decision}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    tracks = "--tracks" in args
    args = [a for a in args if a != "--tracks"]
    if not args:
        raise SystemExit(__doc__)
    data, unplaced, excluded = load()
    progress = read_progress()
    command = args[0]
    if command == "expansions":
        cmd_expansions(data, unplaced, excluded, progress)
    elif command == "list" and len(args) == 2:
        cmd_list(data, excluded, progress, args[1])
    elif command == "next" and len(args) == 2:
        cmd_next(data, excluded, progress, args[1], tracks)
    elif command == "stop" and len(args) == 3 and args[2].isdigit():
        cmd_stop(data, excluded, progress, args[1], int(args[2]), tracks)
    elif command == "decide" and len(args) in (4, 5):
        cmd_decide(data, progress, args[1], args[2], args[3], args[4] if len(args) == 5 else "")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
