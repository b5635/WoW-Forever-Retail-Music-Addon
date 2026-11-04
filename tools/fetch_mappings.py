#!/usr/bin/env python3
"""Download the public WoW data tables that RetailMusic's mapping is built from.

Everything lands in mappings/, so later runs of build_data.py and
mapping_report.py work offline. Run this only to pick up a new game build.

    python tools/fetch_mappings.py              fetch whatever is missing
    python tools/fetch_mappings.py --refresh    download everything again
    python tools/fetch_mappings.py --forever-build 1.60.1.70755
"""
import argparse
import json
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "mappings"
TABLES = ["AreaTable", "ZoneMusic", "SoundKitEntry", "WMOAreaTable", "ZoneIntroMusicTable"]
LISTFILE = "https://github.com/wowdev/wow-listfile/releases/latest/download/community-listfile.csv"
AGENT = {"User-Agent": "RetailMusic-addon-tools"}


def get(url, dest):
    req = urllib.request.Request(url, headers=AGENT)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(req, timeout=600) as resp, open(tmp, "wb") as f:
        while chunk := resp.read(1 << 20):
            f.write(chunk)
    tmp.replace(dest)


def latest_builds():
    req = urllib.request.Request("https://wago.tools/api/builds", headers=AGENT)
    with urllib.request.urlopen(req, timeout=60) as resp:
        builds = json.load(resp)
    return builds["wow"][0]["version"], builds["wowf"][0]["version"]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refresh", action="store_true", help="download again even if cached")
    ap.add_argument("--forever-build", help="Forever build, default: newest published")
    ap.add_argument("--retail-build", help="retail build, default: newest published")
    args = ap.parse_args()

    retail, forever = latest_builds()
    retail, forever = args.retail_build or retail, args.forever_build or forever
    print(f"retail {retail}, forever {forever}")

    for label, build in (("retail", retail), ("forever", forever)):
        folder = OUT / label
        folder.mkdir(parents=True, exist_ok=True)
        for table in TABLES:
            dest = folder / f"{table}.csv"
            if dest.exists() and not args.refresh:
                continue
            print(f"  {label}/{table}")
            get(f"https://wago.tools/db2/{table}/csv?build={build}", dest)

    music = OUT / "listfile_music.csv"
    if args.refresh or not music.exists():
        full = OUT / "listfile_full.tmp"
        print("  community listfile (about 150 MB, only music paths are kept)")
        get(LISTFILE, full)
        kept = 0
        with open(full, encoding="utf-8", errors="replace") as src, open(music, "w", encoding="utf-8", newline="\n") as dst:
            for line in src:
                if "/music/" in line.lower() or ";sound/music" in line.lower():
                    dst.write(line.rstrip("\r\n").lower() + "\n")
                    kept += 1
        full.unlink()
        print(f"  kept {kept} music paths")

    manifest = OUT / "manifest.json"
    manifest.write_text(json.dumps({
        "retail_build": retail,
        "forever_build": forever,
        "fetched": time.strftime("%Y-%m-%d"),
        "sources": ["https://wago.tools/db2", LISTFILE],
    }, indent=2), encoding="utf-8")
    print("cached in", OUT)


if __name__ == "__main__":
    sys.exit(main())
