from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .core import Options, check_bibtex
from .make_bibtex import make_bibtex_from_query
from .render import render_html_report


def read_ads_key(path: Path | None) -> str | None:
    if path and path.exists():
        return path.read_text(encoding="utf-8").strip()
    return os.environ.get("NASA_ADS_API_KEY")


def add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--ads-api-key-file", type=Path, default=Path(".ads_api_key"), help="Local file containing the NASA ADS API key.")
    parser.add_argument("--timeout-s", type=int, default=20)


def run_check(args: argparse.Namespace) -> None:
    args.out_dir.mkdir(parents=True, exist_ok=True)
    cache_path = args.cache or (args.out_dir / "cache.json")
    options = Options(
        ads_api_key=read_ads_key(args.ads_api_key_file),
        timeout_s=args.timeout_s,
        check_web=not args.no_web,
    )
    report = check_bibtex(args.bibtex, options, cache_path=cache_path)
    (args.out_dir / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    (args.out_dir / "report.html").write_text(render_html_report(report), encoding="utf-8")
    print(f"wrote {args.out_dir / 'report.html'}")
    print(f"wrote {args.out_dir / 'report.json'}")
    print(f"summary: {report['summary']['ok']} OK, {report['summary']['check']} CHECK, {report['summary']['total']} total")


def run_make_bibtex(args: argparse.Namespace) -> None:
    options = Options(
        ads_api_key=read_ads_key(args.ads_api_key_file),
        timeout_s=args.timeout_s,
    )
    result = make_bibtex_from_query(args.query, options, rows=args.rows)
    if args.json_out:
        args.json_out.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    if args.list:
        for idx, candidate in enumerate(result["candidates"]):
            doi = candidate.get("doi", "")
            print(f"[{idx}] {candidate['source']} {candidate.get('year', '')} {candidate.get('title', '')} {doi}")
    if not result["candidates"]:
        raise SystemExit("no Crossref or ADS candidates found")
    index = args.index
    if index >= len(result["candidates"]):
        raise SystemExit(f"candidate index {index} out of range; found {len(result['candidates'])}")
    bibtex = result["candidates"][index]["bibtex"]
    if args.output:
        args.output.write_text(bibtex + "\n", encoding="utf-8")
        print(f"wrote {args.output}")
    else:
        print(bibtex)


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description="Check BibTeX references or create BibTeX entries from Crossref/NASA ADS.")
    subparsers = parser.add_subparsers(dest="command")

    check_parser = subparsers.add_parser("check", help="Check a BibTeX file.")
    check_parser.add_argument("bibtex", type=Path, help="BibTeX file to check.")
    check_parser.add_argument("--out-dir", type=Path, default=Path("reference_report"), help="Directory for report.html and report.json.")
    check_parser.add_argument("--cache", type=Path, help="Optional API response cache. Defaults to <out-dir>/cache.json.")
    add_common_args(check_parser)
    check_parser.add_argument("--no-web", action="store_true", help="Skip cited URL checks.")
    check_parser.set_defaults(func=run_check)

    make_parser = subparsers.add_parser("make-bibtex", help="Create a BibTeX entry from a DOI, ADS bibcode, or title query.")
    make_parser.add_argument("query", help="DOI, ADS bibcode, or bibliographic title/search query.")
    make_parser.add_argument("--rows", type=int, default=5, help="Candidates to request from each source.")
    make_parser.add_argument("--index", type=int, default=0, help="Candidate index to emit.")
    make_parser.add_argument("--list", action="store_true", help="Print candidate list before emitting BibTeX.")
    make_parser.add_argument("--output", type=Path, help="Write selected BibTeX entry to this file.")
    make_parser.add_argument("--json-out", type=Path, help="Write candidate metadata JSON to this file.")
    add_common_args(make_parser)
    make_parser.set_defaults(func=run_make_bibtex)

    if argv and argv[0] not in {"check", "make-bibtex", "-h", "--help"} and not argv[0].startswith("-"):
        argv = ["check", *argv]
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        raise SystemExit(2)
    args.func(args)


if __name__ == "__main__":
    main()
