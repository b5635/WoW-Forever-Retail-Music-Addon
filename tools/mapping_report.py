#!/usr/bin/env python3
"""Shows what is and isn't mapped. Writes to reports/:

  summary.txt      the totals, and each zone at a glance
  areas.csv        every Forever zone and subzone: its music, and what the addon adds
  tracks.csv       every file in music/: where it plays, or that it's unused
  retail_sets.csv  every retail music set: how much of it is used, to find more to suggest
  categories.csv   every group of subzones with the same Forever music: how many, and its tracks
  retail_set_files.csv  every file in each retail set, for tools/walkthrough.py
"""
import collections
import csv
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import rm_mapping as rm  # noqa: E402


def write_csv(name, header, rows):
    with open(rm.REPORTS / name, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main():
    m = rm.Mapping()
    rm.REPORTS.mkdir(exist_ok=True)
    places = sorted(m.places.values(), key=lambda p: (p["zone"], p["sub"]))

    write_csv("areas.csv",
              ["zone", "subzone", "map", "status", "mapped", "forever_set", "forever_tracks", "retail_set",
               "official_added", "suggested_added", "suggested_sets", "category", "same_as_zone", "unchecked", "found_in", "note"],
              [[p["zone"], p["sub"], p["map"], m.status(p), m.mapped(p), m.forever_sets(p), len(p["native"]), p["rset"],
                len(p["official"]), len(p["suggested"]), "; ".join(p.get("suggest_sets", [])),
                p["category"], "ticked" if p.get("same_as_zone") else "can tick" if p.get("can_match_zone") else "",
                sum(map(len, p.get("unchecked", {}).values())), p["source"], p["note"]]
               for p in places])

    in_category = collections.defaultdict(list)
    for p in places:
        if p["category"]:
            in_category[p["category"]].append(p)
    category_rows = []
    for name, group in sorted(m.categories.items()):
        members = in_category[name]
        minutes = sum(m.seconds[t] for t in group["tracks"]) // 60
        category_rows.append([name, "; ".join(group["sets"]), len(members),
                              len({p["zone"] for p in members}), len(group["tracks"]), minutes,
                              "; ".join(sorted(group["retail_sets"]))])
    write_csv("categories.csv",
              ["category", "forever_sets", "subzones", "zones", "tracks", "minutes", "retail_sets"], category_rows)

    where = collections.defaultdict(lambda: {"official": [], "suggested": [], "category": []})
    unchecked = collections.defaultdict(list)
    for p in places:
        label = p["zone"] + (f" > {p['sub']}" if p["sub"] else "")
        for kind in ("official", "suggested"):
            for track in p[kind]:
                where[track][kind].append(label)
            for track in p.get("unchecked", {}).get(kind, []):
                unchecked[track].append(label)
    for name, group in m.categories.items():
        for track in group["tracks"]:
            where[track]["category"].append(f"category: {name}")
        for track in group["unchecked"]:
            unchecked[track].append(f"category: {name}")

    sets_of = collections.defaultdict(set)
    for z in m.R.zm.values():
        for f in m.R.files(z["ID"]):
            path = m.fd.get(f)
            rel = path and m.local.get(path.rsplit("/", 1)[-1])
            if rel:
                sets_of[rel].add(z["SetName"])

    rows, by_folder = [], collections.defaultdict(collections.Counter)
    for rel in sorted(m.local.values()):
        w = where.get(rel, {"official": [], "suggested": [], "category": []})
        status = ("official" if w["official"] else "suggested" if w["suggested"]
                  else "category" if w["category"] else "unused")
        folder = rel.split("/")[0] if "/" in rel else "(top level)"
        by_folder[folder][status] += 1
        mapped = "; ".join(
            name for name, used_there in (("Retail", w["official"]), ("AI", w["suggested"] + w["category"])) if used_there
        )
        rows.append([rel, folder, m.seconds.get(rel, 0), status, mapped, len(w["official"]) + len(w["suggested"]),
                     "; ".join((w["official"] + w["suggested"] + w["category"])[:6]),
                     "; ".join(unchecked.get(rel, [])),
                     "; ".join(sorted(sets_of.get(rel, []))[:6])])
    write_csv("tracks.csv", ["file", "folder", "seconds", "status", "mapped", "places", "first_places", "unchecked", "retail_sets"], rows)

    used = set(where)
    set_rows = []
    all_sets = collections.defaultdict(set)
    for rel, sets in sets_of.items():
        for name in sets:
            all_sets[name].add(rel)
    for name, files in sorted(all_sets.items()):
        set_rows.append([name, len(files), len(files & used), rm.NOT_AMBIENT.search(name) is not None,
                         name.lower() in m.excl_sets, "; ".join(sorted(f.rsplit('/', 1)[-1] for f in files)[:3])])
    write_csv("retail_sets.csv", ["retail_set", "tracks_in_music", "tracks_used", "battle_or_pvp", "excluded", "examples"], set_rows)

    retail_places = collections.defaultdict(set)
    for a in m.R.areas.values():
        name = m.R.setname(a["ZoneMusic"])
        if name:
            retail_places[name].add(a["AreaName_lang"])
    status_of = {row[0]: row[3] for row in rows}
    seconds_of = {row[0]: row[2] for row in rows}
    places_of = {row[0]: row[6] for row in rows}
    write_csv("retail_set_files.csv", ["retail_set", "file", "seconds", "status", "first_places", "retail_places"],
              [[name, rel, seconds_of[rel], status_of[rel], places_of[rel], "; ".join(sorted(retail_places[name])[:8])]
               for name, files in sorted(all_sets.items()) for rel in sorted(files)])

    def top_zone(area):
        seen = set()
        while area["ParentAreaID"] in m.R.areas and area["ID"] not in seen:
            seen.add(area["ID"])
            area = m.R.areas[area["ParentAreaID"]]
        return area["AreaName_lang"]

    place_rows = set()
    for a in m.R.areas.values():
        name = m.R.setname(a["ZoneMusic"])
        if name:
            place_rows.add((name, top_zone(a), a["AreaName_lang"], "area"))
    for r in m.R.wmo:
        name, area = m.R.setname(r["ZoneMusic"]), m.R.areas.get(r["AreaTableID"])
        if name and area and r["AreaName_lang"]:
            place_rows.add((name, top_zone(area), r["AreaName_lang"], "interior"))
    write_csv("retail_set_places.csv", ["retail_set", "zone", "place", "kind"], sorted(place_rows))

    status = collections.Counter(m.status(p) for p in places)
    total = collections.Counter()
    for counter in by_folder.values():
        total.update(counter)
    manifest = json.loads((rm.MAPPINGS / "manifest.json").read_text(encoding="utf-8-sig"))
    native = {f for p in places for f in p["native"]}
    unknown = sum(1 for f in native if f not in m.native_seconds)

    out = [
        "RetailMusic mapping report",
        f"Forever build {manifest.get('forever_build')}, tables fetched {manifest.get('fetched')}",
        "",
        "PLACES",
        f"  {len(places)} zones and subzones",
    ]
    out += [f"  {count:5}  {name}" for name, count in status.most_common()]
    out += ["", "FILES IN music/", f"  {sum(total.values())} files"]
    out += [f"  {total[k]:5}  {k}" for k in ("official", "suggested", "category", "unused")]
    out += ["", f"  {'folder':22}{'official':>9}{'suggested':>10}{'category':>9}{'unused':>8}"]
    for folder, c in sorted(by_folder.items()):
        out.append(f"  {folder:22}{c['official']:>9}{c['suggested']:>10}{c['category']:>9}{c['unused']:>8}")
    out += ["", "CATEGORIES (subzones with the same Forever music, and the retail tracks they share)",
            f"  {'category':22}{'subzones':>9}{'zones':>7}{'tracks':>8}{'minutes':>9}"]
    for row in category_rows:
        out.append(f"  {row[0]:22}{row[2]:>9}{row[3]:>7}{row[4]:>8}{row[5]:>9}")
    out += ["", "ZONES (official and suggested tracks added, in the zone itself / its subzones)"]
    zones = collections.defaultdict(list)
    for p in places:
        zones[p["zone"]].append(p)
    for zone, ps in sorted(zones.items()):
        base = next((p for p in ps if not p["sub"]), None)
        subs = [p for p in ps if p["sub"] and (p["official"] or p["suggested"])]
        if not subs and not (base and (base["official"] or base["suggested"])):
            continue
        o = len(base["official"]) if base else 0
        s = len(base["suggested"]) if base else 0
        out.append(f"  {zone:32} +{o:<3} official  +{s:<3} suggested  {len(subs):>3} subzones")
    out += ["", f"Forever tracks of unknown length: {unknown} (they use {rm.NATIVE_FALLBACK} seconds)"]
    if m.warnings:
        out += ["", "WARNINGS"] + [f"  {w}" for w in m.warnings]
    (rm.REPORTS / "summary.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out[:out.index("ZONES (official and suggested tracks added, in the zone itself / its subzones)")]))
    print(f"\nFull report in {rm.REPORTS}")


if __name__ == "__main__":
    sys.exit(main())
