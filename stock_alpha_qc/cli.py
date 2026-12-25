"""Command line interface for stock-alpha-qc."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from . import __version__
from .analysis import QCConfig, scan_assets
from .contact import build_contact_sheets
from .metadata import load_metadata_csv
from .report import write_html, write_json
from .samples import generate_dataset

EXPLAIN_TEXT = """\
Checks performed on every asset
-------------------------------
missing_alpha       No alpha channel (RGB / L mode PNG). Error.
non_rgba_mode       Alpha exists but the PNG is LA or palette mode. Warning.
not_png             File is not a PNG (wrong format or extension). Error.
low_resolution      Fewer megapixels than --min-mp (default 4). Error.
large_file          Bigger than --max-mb (default 50 MB). Warning.
empty_alpha         Fully transparent image. Error.
opaque_alpha        RGBA but alpha is 255 everywhere (background not removed). Warning.
low_content         Less than 1% of the canvas has any pixel. Warning.
content_touches_edge  Subject reaches the canvas border (possible crop). Warning.
halo_residue        Faint pixels (0 < alpha <= 63) more than 2 px from any solid pixel
                    (alpha >= 200). >= --halo-warn (1%) warns, >= --halo-error (5%) errors.
                    A clean anti-aliased edge is next to solid pixels and is not counted.
translucent_area    Semi-transparent pixels (0 < alpha < 255). >= --semi-warn (8%)
                    warns, >= --semi-error (30%) errors.

Metadata CSV checks (when --csv is given)
-----------------------------------------
missing_metadata    Asset has no row in the CSV. Warning.
title_missing       Empty title. Error.
title_too_short     Fewer than --title-min characters (default 10). Warning.
title_too_long      More than --title-max characters (default 200). Error.
too_few_keywords    Fewer than --keywords-min (default 5). Warning.
too_many_keywords   More than --keywords-max (default 49). Error.
duplicate_keywords  Same keyword repeated (case-insensitive). Warning.
duplicate_title     Another asset uses the same title. Warning.

Exit status is 0 unless --fail-on warning or --fail-on error is given.
"""


def _config_from_args(args: argparse.Namespace) -> QCConfig:
    return QCConfig(
        min_megapixels=args.min_mp,
        max_file_mb=args.max_mb,
        semi_alpha_warn=args.semi_warn,
        semi_alpha_error=args.semi_error,
        halo_warn=args.halo_warn,
        halo_error=args.halo_error,
        title_min_chars=args.title_min,
        title_max_chars=args.title_max,
        keywords_min=args.keywords_min,
        keywords_max=args.keywords_max,
        recursive=args.recursive,
    )


def cmd_scan(args: argparse.Namespace) -> int:
    config = _config_from_args(args)
    metadata = None
    if args.csv:
        metadata = load_metadata_csv(args.csv)
    report = scan_assets(Path(args.directory), config, metadata)
    summary = report.summary()

    print(f"Scanned {summary['total']} PNG assets in {report.root}")
    print(f"  clean    {summary['clean']}")
    print(f"  warning  {summary['warnings']}")
    print(f"  error    {summary['errors']}")
    if report.unreadable:
        print(f"  unreadable {len(report.unreadable)}")
    if metadata is not None:
        info = report.metadata_info
        print(
            f"Metadata: {info['rows']} rows, {info['matched']} matched, "
            f"{len(info['unknown_files'])} CSV row(s) without a file"
        )
    print(f"Status: {report.overall_status.upper()}")

    flagged = [a for a in report.assets if a.status != "clean"]
    if flagged:
        print("Flagged:")
        limit = 30
        for asset in flagged[:limit]:
            for issue in asset.issues:
                print(f"  {asset.path:<28} [{issue.severity:<7}] {issue.code}: {issue.message}")
        if len(flagged) > limit:
            print(f"  … and {len(flagged) - limit} more flagged assets (see the report)")

    if args.json:
        path = write_json(report, Path(args.json))
        print(f"JSON report: {path}")
    if args.html:
        path = write_html(report, Path(args.html), include_thumbnails=not args.no_thumbnails)
        print(f"HTML report: {path}")
    if args.sheets_dir:
        sheets = build_contact_sheets(
            report.assets,
            Path(report.root),
            Path(args.sheets_dir),
            tile=args.tile,
            cols=args.cols,
        )
        if sheets:
            print("Contact sheets: " + ", ".join(f"{k}={v}" for k, v in sheets.items()))

    if args.fail_on == "error" and (report.error_count or report.unreadable):
        return 1
    if args.fail_on == "warning" and (report.error_count or report.warning_count or report.unreadable):
        return 1
    return 0


def cmd_samples(args: argparse.Namespace) -> int:
    files = generate_dataset(Path(args.out_dir))
    print(f"Wrote {len(files)} files to {Path(args.out_dir)}")
    for name in files:
        print(f"  {name}")
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    print(EXPLAIN_TEXT.rstrip())
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stock-alpha-qc",
        description="QC for transparent stock PNG assets: alpha/halo checks, metadata validation and contact sheets.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="scan a folder of PNG assets")
    p_scan.add_argument("directory")
    p_scan.add_argument("-r", "--recursive", action="store_true")
    p_scan.add_argument("--csv", metavar="CSV", help="metadata CSV (filename, title, keywords[, category])")
    p_scan.add_argument("--json", metavar="PATH", help="write the JSON report")
    p_scan.add_argument("--html", metavar="PATH", help="write the self-contained HTML report")
    p_scan.add_argument("--no-thumbnails", action="store_true", help="omit embedded thumbnails from HTML")
    p_scan.add_argument("--sheets-dir", metavar="DIR", help="write contact_white.jpg and contact_black.jpg here")
    p_scan.add_argument("--tile", type=int, default=320, help="contact sheet tile size in px (default 320)")
    p_scan.add_argument("--cols", type=int, default=5, help="contact sheet columns (default 5)")
    p_scan.add_argument("--min-mp", type=float, default=4.0, metavar="MP")
    p_scan.add_argument("--max-mb", type=float, default=50.0, metavar="MB")
    p_scan.add_argument("--semi-warn", type=float, default=0.08, metavar="FRAC")
    p_scan.add_argument("--semi-error", type=float, default=0.30, metavar="FRAC")
    p_scan.add_argument("--halo-warn", type=float, default=0.01, metavar="FRAC")
    p_scan.add_argument("--halo-error", type=float, default=0.05, metavar="FRAC")
    p_scan.add_argument("--title-min", type=int, default=10, metavar="CHARS")
    p_scan.add_argument("--title-max", type=int, default=200, metavar="CHARS")
    p_scan.add_argument("--keywords-min", type=int, default=5)
    p_scan.add_argument("--keywords-max", type=int, default=49)
    p_scan.add_argument("--fail-on", choices=["none", "warning", "error"], default="none")
    p_scan.set_defaults(func=cmd_scan)

    p_samples = sub.add_parser("samples", help="write the synthetic sample assets and metadata.csv")
    p_samples.add_argument("out_dir")
    p_samples.set_defaults(func=cmd_samples)

    p_explain = sub.add_parser("explain", help="describe each check and threshold")
    p_explain.set_defaults(func=cmd_explain)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
