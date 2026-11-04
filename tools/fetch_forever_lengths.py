#!/usr/bin/env python3
"""Works out how long Forever's own zone tracks are, so the addon knows when each ends.

Takes the length from the same tune in music/ when there is one. The rest are
downloaded one by one from wago.tools and kept in .resources/forever_music/. Lengths
are saved in mappings/forever_durations.csv. Re-run after a new Forever build.

    python tools/fetch_forever_lengths.py            fetch only what has no length yet
    python tools/fetch_forever_lengths.py --redownload
                                                     also fetch tracks that have a length
                                                     from music/ or an earlier run, unless
                                                     already kept
"""
import argparse
import csv
import json
import pathlib
import sys
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import rm_mapping as rm  # noqa: E402

KEPT = rm.ROOT / ".resources" / "forever_music"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--redownload", action="store_true", help="also fetch tracks that already have a length")
    args = ap.parse_args()

    m = rm.Mapping()
    build = json.loads((rm.MAPPINGS / "manifest.json").read_text(encoding="utf-8-sig"))["forever_build"]
    fdids = set()
    for z in m.F.zm:
        fdids |= m.F.files(z)
    by_norm = {rm.norm_track(k): v for k, v in m.local.items()}
    rows = rm.forever_durations()
    KEPT.mkdir(parents=True, exist_ok=True)
    fetched = 0
    for fdid in sorted(fdids, key=int):
        name = m.fd[fdid].rsplit("/", 1)[-1]
        dest = KEPT / f"{fdid}_{name}"
        if dest.exists():
            rows.setdefault(fdid, rm.probe(dest))
            continue
        rel = by_norm.get(rm.norm_track(m.fd[fdid]))
        if not args.redownload:
            if fdid in rows:
                continue
            if rel and m.seconds.get(rel):
                rows[fdid] = m.seconds[rel]
                continue
        url = f"https://wago.tools/api/casc/{fdid}?version={build}&download"
        req = urllib.request.Request(url, headers={"User-Agent": "RetailMusic-addon-tools"})
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                dest.write_bytes(resp.read())
        except Exception as err:
            print(f"  {fdid}: {err}")
            continue
        sec = rm.probe(dest)
        if sec:
            rows[fdid] = sec
        fetched += 1
        if fetched % 25 == 0:
            print(f"  {fetched} downloaded")
        time.sleep(0.2)
    with open(rm.MAPPINGS / "forever_durations.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["fdid", "seconds"])
        for fdid in sorted(rows, key=int):
            w.writerow([fdid, rows[fdid]])
    print(f"{len(rows)} lengths saved, {fetched} downloaded and kept in {KEPT}, {len(fdids - set(rows))} unknown")


if __name__ == "__main__":
    sys.exit(main())
