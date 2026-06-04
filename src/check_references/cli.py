from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .core import Options, check_bibtex
from .render import render_html_report


def read_ads_key(path: Path | None) -> str | None:
    if path and path.exists():
        return path.read_text(encoding="utf-8").strip()
    return os.environ.get("NASA_ADS_API_KEY")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Check BibTeX references against Crossref, NASA ADS, and cited web pages.")
    parser.add_argument("bibtex", type=Path, help="BibTeX file to check.")
    parser.add_argument("--out-dir", type=Path, default=Path("reference_report"), help="Directory for report.html and report.json.")
    parser.add_argument("--cache", type=Path, help="Optional API response cache. Defaults to <out-dir>/cache.json.")
    parser.add_argument("--ads-api-key-file", type=Path, default=Path(".ads_api_key"), help="Local file containing the NASA ADS API key.")
    parser.add_argument("--timeout-s", type=int, default=20)
    parser.add_argument("--no-web", action="store_true", help="Skip cited URL checks.")
    args = parser.parse_args(argv)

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


if __name__ == "__main__":
    main()

