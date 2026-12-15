import argparse
import json
import sys


def main() -> None:
    ap = argparse.ArgumentParser(prog="yt_likes_sync")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="run the MCP server on stdio (default)")
    s = sub.add_parser("sync", help="one sync run, no Claude needed (for launchd/cron)")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--first-run-limit", type=int, default=40)
    s.add_argument("--format", default="mp3")
    a = ap.parse_args()
    if a.cmd == "sync":
        from . import sync
        try:
            print(json.dumps(sync.sync_likes(dry_run=a.dry_run, first_run_limit=a.first_run_limit, fmt=a.format),
                             indent=1, ensure_ascii=False))
        except RuntimeError as ex:
            sys.exit(f"sync failed: {ex}")
    else:
        from .server import main as serve
        serve()


main()
