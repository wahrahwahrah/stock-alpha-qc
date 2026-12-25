# stock-alpha-qc

Quality control for transparent PNG assets before uploading them to stock marketplaces (Adobe Stock, Shutterstock, Freepik and similar). It checks that each file really is an RGBA PNG at the required size, measures leftover background haze and semi-transparent halos in the alpha channel, validates title/keyword metadata from a CSV, and writes JSON and HTML reports plus white/black contact sheets where fringe problems are easy to see.

Built on numpy and Pillow. Runs locally, no upload.

## Checks

**Alpha & file checks**

| Code | Severity | What it detects |
| --- | --- | --- |
| `missing_alpha` | error | PNG has no alpha channel (RGB / L mode) |
| `non_rgba_mode` | warning | Alpha exists but the PNG is LA or palette mode — convert to 8-bit RGBA |
| `not_png` | error | Not a PNG (wrong format or extension) |
| `low_resolution` | error | Fewer megapixels than `--min-mp` (default 4) |
| `large_file` | warning | Bigger than `--max-mb` (default 50 MB) |
| `empty_alpha` | error | Fully transparent image |
| `opaque_alpha` | warning | RGBA file whose alpha is 255 everywhere — the background was not removed |
| `low_content` | warning | Less than 1% of the canvas has content (excess padding?) |
| `content_touches_edge` | warning | Subject reaches the canvas border (possible crop) |
| `halo_residue` | warning / error | Faint alpha (1–63) more than `halo_dilation_px` (2) pixels away from any solid pixel (alpha ≥ 200). ≥ 1% warns, ≥ 5% errors |
| `translucent_area` | warning / error | Share of semi-transparent pixels (0 < alpha < 255). ≥ 8% warns, ≥ 30% errors |

A clean anti-aliased edge sits right next to solid pixels, so `halo_residue` ignores it. Only low-alpha pixels *far from the subject* — the typical residue of a sloppy background removal — are counted.

**Metadata CSV checks** (when `--csv` is given)

| Code | Severity | Rule |
| --- | --- | --- |
| `missing_metadata` | warning | Asset has no CSV row |
| `title_missing` | error | Empty title |
| `title_too_short` / `title_too_long` | warning / error | Title outside 10–200 characters (configurable) |
| `too_few_keywords` / `too_many_keywords` | warning / error | Keyword count outside 5–49 (configurable) |
| `duplicate_keywords` | warning | Same keyword repeated (case-insensitive) |
| `duplicate_title` | warning | Another asset uses the same title |
| — | info | CSV rows whose file is not in the folder are listed in the report |

## Install

```bash
git clone https://github.com/wahrahwahrah/stock-alpha-qc.git
cd stock-alpha-qc
pip install -e .
```

Requires Python 3.9+, `numpy` and `Pillow`. Or run without installing: `python -m stock_alpha_qc ...`.

## Quick start

Generate the synthetic sample set (procedural shapes only — no real assets):

```console
$ stock-alpha-qc samples samples/synthetic-assets
Wrote 10 files to samples/synthetic-assets
  asset_ring_good.png
  asset_badge_good.png
  asset_lowres.png
  asset_halo_edge.png
  asset_haze_residue.png
  asset_no_alpha.png
  asset_opaque_alpha.png
  asset_touches_edge.png
  asset_empty.png
  metadata.csv
```

Scan it:

```console
$ stock-alpha-qc scan samples/synthetic-assets \
    --csv samples/synthetic-assets/metadata.csv \
    --json report/report.json --html report/report.html \
    --sheets-dir report/sheets
Scanned 9 PNG assets in samples/synthetic-assets
  clean    1
  warning  4
  error    4
Metadata: 8 rows, 7 matched, 1 CSV row(s) without a file
Status: FAIL
Flagged:
  asset_badge_good.png         [warning] too_few_keywords: 4 keywords (minimum 5)
  asset_badge_good.png         [warning] duplicate_keywords: repeated keywords: badge
  asset_badge_good.png         [warning] duplicate_title: title is also used by asset_lowres.png
  asset_empty.png              [error  ] empty_alpha: image is fully transparent — nothing to submit
  asset_empty.png              [warning] missing_metadata: no row for this file in the metadata CSV
  asset_halo_edge.png          [warning] halo_residue: 3.02% of pixels are faint alpha (1–63) more than 2px from any solid area — check for leftover background haze
  asset_haze_residue.png       [error  ] halo_residue: 10.87% of pixels are faint alpha (1–63) more than 2px from any solid area — leftover background haze
  asset_haze_residue.png       [warning] translucent_area: 11.3% of pixels are semi-transparent (alpha 1–254) — check for leftover background or unintended soft shadows
  asset_haze_residue.png       [error  ] title_too_long: title has 210 characters (maximum 200)
  asset_haze_residue.png       [error  ] too_many_keywords: 52 keywords (maximum 49)
  asset_lowres.png             [error  ] low_resolution: 800×600 is 0.48 MP, below the 4 MP minimum
  asset_lowres.png             [warning] duplicate_title: title is also used by asset_badge_good.png
  asset_no_alpha.png           [error  ] missing_alpha: no alpha channel (mode RGB) — export the asset as a 32-bit RGBA PNG
  asset_no_alpha.png           [error  ] title_missing: metadata title is empty
  asset_opaque_alpha.png       [warning] opaque_alpha: alpha channel is fully opaque — the background was not removed
  asset_touches_edge.png       [warning] content_touches_edge: subject touches the canvas edge (may be cropped or unintended)
  asset_touches_edge.png       [warning] missing_metadata: no row for this file in the metadata CSV
JSON report: report/report.json
HTML report: report/report.html
Contact sheets: white=report/sheets/contact_white.jpg, black=report/sheets/contact_black.jpg
```

Scan your own folder:

```bash
stock-alpha-qc scan ~/exports/png-final --csv ~/exports/metadata.csv \
    --html qc/report.html --json qc/report.json --sheets-dir qc/sheets \
    --min-mp 4 --halo-warn 0.01 --halo-error 0.05
```

Use the exit code in a script: `--fail-on error` returns 1 when any error was found, `--fail-on warning` also on warnings. Without it the exit code is 0 as long as the folder could be scanned.

## Commands

| Command | Purpose |
| --- | --- |
| `stock-alpha-qc scan DIR [--csv CSV]` | Analyse every PNG and print the summary; write `--json PATH`, `--html PATH`, `--sheets-dir DIR` |
| `stock-alpha-qc samples OUT_DIR` | Write the synthetic sample assets and `metadata.csv` |
| `stock-alpha-qc explain` | Describe each check, metric and default threshold |

`scan` options: `-r/--recursive`, `--csv CSV`, `--json PATH`, `--html PATH`, `--no-thumbnails`, `--sheets-dir DIR`, `--tile PX` (320), `--cols N` (5), `--min-mp MP` (4), `--max-mb MB` (50), `--semi-warn` / `--semi-error` (0.08 / 0.30), `--halo-warn` / `--halo-error` (0.01 / 0.05), `--title-min` / `--title-max` (10 / 200), `--keywords-min` / `--keywords-max` (5 / 49), `--fail-on none|warning|error`.

## Metadata CSV format

The header row is matched case-insensitively against common names:

| Field | Accepted headers | Notes |
| --- | --- | --- |
| filename | `filename`, `file`, `file_name`, `asset`, `name` | required; relative path or file name |
| title | `title`, `description`, `caption` | required column for title checks |
| keywords | `keywords`, `keyword`, `tags` | separated by `;`, `|` or `,` |
| category | `category`, `categories` | optional |

```csv
filename,title,keywords,category
asset_ring_good.png,Copper ring and slate disc abstract geometric logo element,abstract ring; geometric shape; copper circle; slate disc; logo element,Abstract
```

## How the alpha metrics work

- `transparent_ratio`: pixels with alpha = 0
- `semi_alpha_ratio`: pixels with 0 < alpha < 255
- `faint_alpha_ratio`: pixels with 0 < alpha ≤ 16 (reported as a metric)
- `halo_ratio`: pixels with 0 < alpha ≤ 63 that are **more than 2 pixels away** (4-neighbourhood dilation) from any pixel with alpha ≥ 200
- `content_ratio` / `content_bbox`: pixels with alpha > 0 and their bounding box; `content_touches_edge` when the box reaches the canvas border

## Outputs

- **JSON** (`stock-alpha-qc/report@1`): config, summary, metadata summary (unknown CSV rows, duplicate titles), per-asset metrics, issue list and metadata
- **HTML**: one self-contained file with a verdict banner, stat cards, flagged cards whose thumbnails are composited on a half-white / half-black background (halos show up on one side), the full asset table and metadata checks
- **Contact sheets** (`contact_white.jpg`, `contact_black.jpg`): every asset composited on white and on black in a labelled grid with a green/amber/red status dot — the fastest way to eyeball fringe and haze problems before upload

## Development

```bash
pip install -e .
pip install pytest
pytest -q
```

Tests cover the alpha metrics (clean anti-aliased edges vs. far haze vs. clipped edges), dilation, metadata CSV parsing, every single-asset and metadata check against the generated dataset, contact-sheet geometry, report rendering and the CLI exit codes.

## Roadmap

- Optional PNG text-chunk metadata (`tEXt`: Title / Keywords) as an alternative to CSV
- Bounding-box crop suggestion and automatic re-export (add/subtract transparent margin)
- Batch halo heat-map thumbnails
- Parallel workers for large catalogs

## License

MIT © Seokjong Yoon
