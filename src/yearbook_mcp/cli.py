"""Command line: run the MCP server, or use the tools directly."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import webbrowser
from pathlib import Path

from . import __version__


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]  # Chinese text on Windows consoles
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(
        prog="yearbook",
        description="Your year in review from your own data exports, made on your computer. "
        "With no command, runs the MCP server on stdio.",
    )
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="run the MCP server on stdio (the default)")

    def common(p, year=True):
        p.add_argument("paths", nargs="+", help="export folders, zip files or files")
        p.add_argument("--tz", help="timezone, e.g. America/New_York or +08:00 (default: this computer's)")
        if year:
            p.add_argument("--year", type=int, help="year (default: the latest with data)")
            p.add_argument("--netflix-profile", help="count only this Netflix profile")

    common(sub.add_parser("scan", help="show which export files were found"), year=False)
    p = sub.add_parser("summary", help="print the year in review as JSON")
    common(p)
    p.add_argument("--search-terms", action="store_true", help="include top search terms")
    p = sub.add_parser("report", help="write the HTML year-in-review page")
    common(p)
    p.add_argument("-o", "--output", help="output .html file (default: ~/yearbook-<year>.html)")
    p.add_argument("--lang", choices=("en", "zh"), default="en", help="language shown first")
    p.add_argument("--privacy", choices=("share", "full"), default="share")
    p.add_argument("--search-terms", action="store_true", help="show top search terms in the page")
    p.add_argument("--open", action="store_true", help="open the page in the browser")
    p = sub.add_parser("demo", help="make sample exports with invented data and build a demo page")
    p.add_argument("-o", "--output", help="output .html file (default: a temporary file)")
    p.add_argument("--lang", choices=("en", "zh"), default="en")
    p.add_argument("--open", action="store_true", help="open the page in the browser")
    p = sub.add_parser("guide", help="how to download each export")
    p.add_argument("--lang", choices=("en", "zh"), default="en")
    p.add_argument("platform", nargs="?", help="spotify, google, netflix or apple_health")
    args = ap.parse_args(argv)

    if args.cmd in (None, "serve"):
        from .server import main as serve

        serve()
        return 0

    from . import api
    from .errors import InputError

    try:
        if args.cmd == "scan":
            _print(api.scan_exports(args.paths, args.tz))
        elif args.cmd == "summary":
            _print(api.year_in_review(args.paths, args.year, args.tz, args.netflix_profile,
                                      include_search_terms=args.search_terms))
        elif args.cmd == "report":
            res = api.build_report(args.paths, args.output, args.year, args.tz, args.lang, args.privacy,
                                   args.search_terms, args.netflix_profile)
            _print(res)
            if args.open:
                webbrowser.open(Path(res["report"]).as_uri())
        elif args.cmd == "demo":
            from .samples import write_samples

            folder = Path(tempfile.mkdtemp(prefix="yearbook-demo-"))
            paths = [str(p) for p in write_samples(folder)]
            out = args.output or str(folder / "yearbook-demo.html")
            res = api.build_report(paths, out, 2026, "America/New_York", args.lang, "share", False, "Alex")
            res["sample_exports"] = str(folder)
            _print(res)
            if args.open:
                webbrowser.open(Path(res["report"]).as_uri())
        elif args.cmd == "guide":
            for app, steps in api.export_guide(args.platform, args.lang).items():
                print(f"\n{app}")
                for i, s in enumerate(steps, 1):
                    print(f"  {i}. {s}")
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0
