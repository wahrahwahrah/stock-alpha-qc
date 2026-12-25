"""JSON and self-contained HTML report writers."""

from __future__ import annotations

import base64
import html
import io
import json
from pathlib import Path
from typing import Optional

from PIL import Image

from .analysis import AssetResult, DatasetReport
from .contact import split_composite

__all__ = ["write_json", "render_html", "write_html"]

STATUS_COLOUR = {"clean": "#15803d", "warning": "#b45309", "error": "#b91c1c"}
STATUS_BG = {"clean": "#dcfce7", "warning": "#fef3c7", "error": "#fee2e2"}
VERDICT_TEXT = {
    "pass": "PASS — every asset is ready to submit",
    "warn": "WARN — review the flagged assets before upload",
    "fail": "FAIL — fix the flagged assets first",
}
VERDICT_COLOUR = {"pass": "#15803d", "warn": "#b45309", "fail": "#b91c1c"}


def write_json(report: DatasetReport, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _fmt_bytes(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    return f"{size / 1024:.0f} KB"


def _pct(value: Optional[float], digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.{digits}f}%"


def _thumb_data_uri(path: Path, width: int = 360) -> Optional[str]:
    try:
        with Image.open(path) as im:
            composite = split_composite(im, width)
            buf = io.BytesIO()
            composite.save(buf, format="JPEG", quality=72)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001 - thumbnail is optional
        return None


def _flagged_card(asset: AssetResult, root: Path, include_thumbnails: bool) -> str:
    thumb_html = ""
    if include_thumbnails:
        uri = _thumb_data_uri(root / asset.path)
        if uri:
            thumb_html = f'<img src="{uri}" alt="{html.escape(asset.filename)}" loading="lazy">'
    chips = "\n".join(
        f'<li class="{html.escape(issue.severity)}"><strong>{html.escape(issue.code)}</strong> {html.escape(issue.message)}</li>'
        for issue in asset.issues
    )
    meta = f"{asset.width} × {asset.height} px &middot; {asset.megapixels:.1f} MP &middot; {_fmt_bytes(asset.file_size_bytes)} &middot; {html.escape(asset.mode)}"
    if asset.metadata and asset.metadata.get("title"):
        meta += f' &middot; “{html.escape(asset.metadata["title"][:60])}”'
    return f"""      <article class="card">
        <div class="thumb">{thumb_html or '<span class="noimg">no preview</span>'}</div>
        <div class="body">
          <header><span class="dot" style="background:{STATUS_COLOUR[asset.status]}"></span><h3>{html.escape(asset.path)}</h3></header>
          <p class="meta">{meta}</p>
          <ul class="issues">
{chips}
          </ul>
        </div>
      </article>"""


def render_html(report: DatasetReport, include_thumbnails: bool = True) -> str:
    summary = report.summary()
    root = Path(report.root)
    flagged = sorted(
        (a for a in report.assets if a.status != "clean"),
        key=lambda a: (a.status != "error", -(a.halo_ratio or 0.0)),
    )
    flagged_html = "\n".join(_flagged_card(a, root, include_thumbnails) for a in flagged) or (
        '<p class="empty">No flagged assets — every file passed the checks.</p>'
    )

    rows = "\n".join(
        f"""        <tr>
          <td class="name">{html.escape(a.path)}</td>
          <td>{a.width}×{a.height}</td>
          <td>{a.megapixels:.1f}</td>
          <td>{_fmt_bytes(a.file_size_bytes)}</td>
          <td>{html.escape(a.mode)}</td>
          <td>{_pct(a.semi_alpha_ratio)}</td>
          <td>{_pct(a.faint_alpha_ratio)}</td>
          <td>{_pct(a.halo_ratio)}</td>
          <td>{a.metadata['keywords_count'] if a.metadata else '—'}</td>
          <td><span class="pill" style="color:{STATUS_COLOUR[a.status]};background:{STATUS_BG[a.status]}">{a.status}</span></td>
        </tr>"""
        for a in sorted(report.assets, key=lambda r: (r.status == "clean", r.filename))
    )

    meta = report.metadata_info
    unknown = meta.get("unknown_files") or []
    unknown_items = "\n".join(f"<li><code>{html.escape(u)}</code></li>" for u in unknown) or "<li>none</li>"
    dup_items = "\n".join(
        f"<li>{html.escape(title)} — {html.escape(', '.join(files))}</li>" for title, files in report.duplicate_titles.items()
    ) or "<li>none</li>"
    unreadable_html = ""
    if report.unreadable:
        items = "\n".join(
            f"<li><code>{html.escape(u['path'])}</code> — {html.escape(u['error'])}</li>" for u in report.unreadable
        )
        unreadable_html = f"""
  <section class="panel">
    <h2>Unreadable files</h2>
    <ul class="plain">
{items}
    </ul>
  </section>"""

    verdict = report.overall_status
    cfg = report.config
    root_name = html.escape(root.name or str(root))
    metadata_line = (
        f"metadata: {html.escape(Path(meta['csv']).name)} ({meta['rows']} rows, {meta['matched']} matched)"
        if meta.get("csv")
        else "metadata: no CSV supplied"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Alpha QC — {root_name}</title>
<style>
  :root {{ --ink:#0f172a; --slate:#475569; --muted:#64748b; --line:#e2e8f0; --paper:#f8fafc; --card:#ffffff; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; color:var(--ink); background:var(--paper); line-height:1.5; }}
  header.top {{ background:var(--ink); color:#f1f5f9; padding:28px 32px; }}
  header.top .eyebrow {{ font-size:11px; letter-spacing:.14em; text-transform:uppercase; color:#7dd3fc; margin:0 0 6px; }}
  header.top h1 {{ margin:0; font-size:24px; font-weight:600; letter-spacing:-.01em; }}
  header.top p {{ margin:6px 0 0; color:#94a3b8; font-size:13px; }}
  main {{ max-width:1120px; margin:0 auto; padding:24px 32px 48px; }}
  .verdict {{ display:flex; align-items:center; gap:10px; font-weight:600; font-size:14px; padding:12px 16px; border-radius:8px; border:1px solid {VERDICT_COLOUR[verdict]}33; background:{VERDICT_COLOUR[verdict]}12; color:{VERDICT_COLOUR[verdict]}; margin-bottom:20px; }}
  .stats {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(140px, 1fr)); gap:12px; margin-bottom:22px; }}
  .stat {{ background:var(--card); border:1px solid var(--line); border-radius:8px; padding:14px 16px; }}
  .stat .label {{ font-size:11px; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); margin:0 0 4px; }}
  .stat .value {{ font-size:22px; font-weight:600; font-variant-numeric:tabular-nums; margin:0; }}
  .panel {{ background:var(--card); border:1px solid var(--line); border-radius:8px; padding:20px 22px; margin-bottom:20px; }}
  .panel h2 {{ font-size:14px; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); margin:0 0 14px; font-weight:600; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(320px, 1fr)); gap:14px; }}
  .card {{ border:1px solid var(--line); border-radius:8px; overflow:hidden; background:var(--card); }}
  .thumb {{ background:#0b1220; aspect-ratio:16 / 10; display:flex; align-items:center; justify-content:center; }}
  .thumb img {{ width:100%; height:100%; object-fit:contain; display:block; }}
  .noimg {{ color:#64748b; font-size:12px; }}
  .card .body {{ padding:12px 14px 14px; }}
  .card header {{ display:flex; align-items:center; gap:8px; }}
  .card h3 {{ margin:0; font-size:14px; font-weight:600; word-break:break-all; }}
  .dot {{ width:9px; height:9px; border-radius:50%; flex:none; }}
  .meta {{ font-size:12px; color:var(--muted); margin:4px 0 8px; }}
  ul.issues {{ list-style:none; margin:0; padding:0; font-size:12.5px; }}
  ul.issues li {{ padding:4px 8px; border-radius:5px; margin-bottom:4px; }}
  ul.issues li.error {{ background:#fee2e2; color:#991b1b; }}
  ul.issues li.warning {{ background:#fef3c7; color:#92400e; }}
  ul.issues strong {{ font-weight:600; margin-right:4px; }}
  .legend {{ font-size:12px; color:var(--muted); margin:-4px 0 12px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; font-variant-numeric:tabular-nums; }}
  th {{ text-align:left; font-weight:500; color:var(--muted); border-bottom:1px solid var(--line); padding:6px 6px; }}
  td {{ border-bottom:1px solid #f1f5f9; padding:6px 6px; }}
  td.name {{ word-break:break-all; }}
  .pill {{ display:inline-block; font-size:11px; font-weight:600; letter-spacing:.04em; text-transform:uppercase; padding:2px 7px; border-radius:999px; }}
  .cols {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(260px, 1fr)); gap:24px; }}
  ul.plain {{ margin:0; padding-left:18px; font-size:13px; color:var(--slate); }}
  ul.plain li {{ margin-bottom:4px; word-break:break-word; }}
  code {{ font-family:ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size:12px; background:#f1f5f9; padding:1px 5px; border-radius:4px; }}
  .empty {{ color:var(--muted); font-size:13px; margin:0; }}
  footer {{ max-width:1120px; margin:0 auto; padding:0 32px 32px; font-size:12px; color:var(--muted); }}
  @media (max-width:760px) {{ main {{ padding:20px 16px 36px; }} header.top {{ padding:22px 16px; }} }}
</style>
</head>
<body>
<header class="top">
  <p class="eyebrow">Stock alpha QC</p>
  <h1>{root_name}</h1>
  <p>{summary['total']} PNG assets &middot; scanned {html.escape(report.generated_at)} &middot; {metadata_line} &middot; min {cfg.min_megapixels:g} MP</p>
</header>
<main>
  <div class="verdict">{html.escape(VERDICT_TEXT[verdict])}</div>

  <section class="stats">
    <div class="stat"><p class="label">Assets</p><p class="value">{summary['total']}</p></div>
    <div class="stat"><p class="label">Clean</p><p class="value" style="color:#15803d">{summary['clean']}</p></div>
    <div class="stat"><p class="label">Warnings</p><p class="value" style="color:#b45309">{summary['warnings']}</p></div>
    <div class="stat"><p class="label">Errors</p><p class="value" style="color:#b91c1c">{summary['errors']}</p></div>
    <div class="stat"><p class="label">With alpha</p><p class="value">{summary['with_alpha_channel']}</p></div>
    <div class="stat"><p class="label">Max halo</p><p class="value">{_pct(summary['max_halo_ratio'])}</p></div>
    <div class="stat"><p class="label">Max semi-transparent</p><p class="value">{_pct(summary['max_semi_alpha_ratio'], 1)}</p></div>
  </section>

  <section class="panel">
    <h2>Flagged assets ({len(flagged)})</h2>
    <p class="legend">Thumbnails are composited on white (left half) and black (right half) so halos and haze are visible.</p>
    <div class="cards">
{flagged_html}
    </div>
  </section>

  <section class="panel">
    <h2>All assets</h2>
    <table>
      <thead><tr><th>File</th><th>Dimensions</th><th>MP</th><th>Size</th><th>Mode</th><th>Semi</th><th>Faint</th><th>Halo</th><th>Keywords</th><th>Status</th></tr></thead>
      <tbody>
{rows}
      </tbody>
    </table>
  </section>

  <section class="panel">
    <h2>Metadata checks</h2>
    <div class="cols">
      <div>
        <h3 style="font-size:12px;color:var(--muted);margin:0 0 6px;text-transform:uppercase;letter-spacing:.06em">CSV rows without a file</h3>
        <ul class="plain">
{unknown_items}
        </ul>
      </div>
      <div>
        <h3 style="font-size:12px;color:var(--muted);margin:0 0 6px;text-transform:uppercase;letter-spacing:.06em">Duplicate titles</h3>
        <ul class="plain">
{dup_items}
        </ul>
      </div>
    </div>
  </section>{unreadable_html}
</main>
<footer>Generated by stock-alpha-qc &middot; schema stock-alpha-qc/report@1 &middot; thresholds: halo {cfg.halo_warn * 100:g}% / {cfg.halo_error * 100:g}%, semi-transparent {cfg.semi_alpha_warn * 100:g}% / {cfg.semi_alpha_error * 100:g}%, titles {cfg.title_min_chars}–{cfg.title_max_chars} chars, keywords {cfg.keywords_min}–{cfg.keywords_max}</footer>
</body>
</html>
"""


def write_html(report: DatasetReport, path: Path, include_thumbnails: bool = True) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(report, include_thumbnails=include_thumbnails), encoding="utf-8")
    return path
