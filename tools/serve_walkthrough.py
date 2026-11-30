"""Serves a folder over local HTTP for the walkthrough's listening pages.

    python tools/serve_walkthrough.py page 8743    serves .walkthrough/
    python tools/serve_walkthrough.py music 8744   serves RM_MUSIC_DIR from .env
    python tools/serve_walkthrough.py site 8745    serves docs/, the GitHub Pages zone map

Paths come from the project and .env, so .claude/launch.json holds no machine paths.
Listens on 127.0.0.1 only.
"""
import functools
import http.server
import sys

sys.dont_write_bytecode = True
from rm_mapping import ROOT, music_folder  # noqa: E402


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("page", "music", "site") or not sys.argv[2].isdigit():
        raise SystemExit("usage: serve_walkthrough.py page|music|site PORT")
    which, port = sys.argv[1], int(sys.argv[2])
    if which == "page":
        folder = ROOT / ".walkthrough"
        folder.mkdir(exist_ok=True)
    elif which == "site":
        folder = ROOT / "docs"
    else:
        folder = music_folder()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
    print(f"Serving {folder} at http://localhost:{port}/", flush=True)
    http.server.ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()


if __name__ == "__main__":
    main()
