"""Alpha-channel analysis and dataset checks for transparent stock PNG assets.

Metrics (all ratios are over the full image area unless noted)
---------------------------------------------------------------
transparent_ratio   pixels with alpha == 0
opaque_ratio        pixels with alpha == 255
semi_alpha_ratio    pixels with 0 < alpha < 255
faint_alpha_ratio   pixels with 0 < alpha <= 16
halo_ratio          faint pixels (0 < alpha <= 63) more than ``halo_dilation_px``
                    pixels away from any solid pixel (alpha >= 200). A clean
                    anti-aliased edge is adjacent to solid pixels, so only
                    leftover background haze far from the subject is counted.
content_ratio       pixels with alpha > 0
content_bbox        bounding box of non-transparent pixels
"""

from __future__ import annotations

import os
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from .metadata import MetadataRow, MetadataTable

SCHEMA = "stock-alpha-qc/report@1"
Image.MAX_IMAGE_PIXELS = 200_000_000


@dataclass
class QCConfig:
    min_megapixels: float = 4.0
    max_file_mb: float = 50.0
    semi_alpha_warn: float = 0.08
    semi_alpha_error: float = 0.30
    halo_warn: float = 0.01
    halo_error: float = 0.05
    halo_alpha_max: int = 63
    halo_solid_alpha: int = 200
    halo_dilation_px: int = 2
    faint_alpha_max: int = 16
    min_content_ratio: float = 0.01
    title_min_chars: int = 10
    title_max_chars: int = 200
    keywords_min: int = 5
    keywords_max: int = 49
    extensions: Tuple[str, ...] = (".png",)
    recursive: bool = False

    def to_dict(self) -> dict:
        data = asdict(self)
        data["extensions"] = list(self.extensions)
        return data


@dataclass
class Issue:
    severity: str  # "error" | "warning" | "info"
    code: str
    message: str


@dataclass
class AssetResult:
    path: str
    filename: str
    width: int
    height: int
    megapixels: float
    file_size_bytes: int
    format: str
    mode: str
    has_alpha: bool
    transparent_ratio: Optional[float]
    opaque_ratio: Optional[float]
    semi_alpha_ratio: Optional[float]
    faint_alpha_ratio: Optional[float]
    halo_ratio: Optional[float]
    content_ratio: Optional[float]
    content_bbox: Optional[List[int]]
    touches_edge: Optional[bool]
    issues: List[Issue] = field(default_factory=list)
    metadata: Optional[dict] = None

    @property
    def status(self) -> str:
        if any(i.severity == "error" for i in self.issues):
            return "error"
        if any(i.severity == "warning" for i in self.issues):
            return "warning"
        return "clean"

    def to_dict(self) -> dict:
        data = asdict(self)
        data["status"] = self.status
        return data


@dataclass
class DatasetReport:
    root: str
    config: QCConfig
    assets: List[AssetResult]
    unreadable: List[dict]
    metadata_info: dict
    duplicate_titles: Dict[str, List[str]]
    generated_at: str

    @property
    def error_count(self) -> int:
        return sum(1 for a in self.assets if a.status == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for a in self.assets if a.status == "warning")

    @property
    def clean_count(self) -> int:
        return sum(1 for a in self.assets if a.status == "clean")

    @property
    def overall_status(self) -> str:
        if self.error_count or self.unreadable:
            return "fail"
        if self.warning_count:
            return "warn"
        return "pass"

    def summary(self) -> dict:
        total = len(self.assets)
        with_alpha = [a for a in self.assets if a.has_alpha]
        return {
            "total": total,
            "clean": self.clean_count,
            "warnings": self.warning_count,
            "errors": self.error_count,
            "unreadable": len(self.unreadable),
            "overall_status": self.overall_status,
            "with_alpha_channel": len(with_alpha),
            "total_megapixels": round(sum(a.megapixels for a in self.assets), 1),
            "max_halo_ratio": round(max((a.halo_ratio or 0.0) for a in with_alpha), 5) if with_alpha else None,
            "max_semi_alpha_ratio": round(max((a.semi_alpha_ratio or 0.0) for a in with_alpha), 5) if with_alpha else None,
            "duplicate_title_groups": len(self.duplicate_titles),
        }

    def to_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "generated_at": self.generated_at,
            "root": self.root,
            "config": self.config.to_dict(),
            "summary": self.summary(),
            "metadata": self.metadata_info,
            "duplicate_titles": self.duplicate_titles,
            "unreadable": self.unreadable,
            "assets": [a.to_dict() for a in self.assets],
        }


# ---------------------------------------------------------------------------
# Image analysis
# ---------------------------------------------------------------------------


def dilate(mask: np.ndarray, iterations: int = 2) -> np.ndarray:
    """Binary dilation with a 4-neighbourhood applied ``iterations`` times."""

    out = mask.copy()
    for _ in range(max(0, iterations)):
        grown = out.copy()
        grown[1:, :] |= out[:-1, :]
        grown[:-1, :] |= out[1:, :]
        grown[:, 1:] |= out[:, :-1]
        grown[:, :-1] |= out[:, 1:]
        out = grown
    return out


def alpha_metrics(alpha: np.ndarray, config: QCConfig) -> dict:
    """Compute all alpha-derived metrics for a 2-D uint8 alpha array."""

    a = alpha
    total = a.size
    transparent = a == 0
    opaque = a == 255
    semi = (a > 0) & (a < 255)
    faint = (a > 0) & (a <= config.faint_alpha_max)
    solid = a >= config.halo_solid_alpha
    near_solid = dilate(solid, config.halo_dilation_px)
    halo = (a > 0) & (a <= config.halo_alpha_max) & ~near_solid
    content = a > 0

    bbox = None
    touches_edge = False
    if content.any():
        rows = np.flatnonzero(content.any(axis=1))
        cols = np.flatnonzero(content.any(axis=0))
        h, w = a.shape
        bbox = [int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1]
        touches_edge = bbox[0] == 0 or bbox[1] == 0 or bbox[2] == w or bbox[3] == h

    return {
        "transparent_ratio": round(float(transparent.mean()), 5),
        "opaque_ratio": round(float(opaque.mean()), 5),
        "semi_alpha_ratio": round(float(semi.mean()), 5),
        "faint_alpha_ratio": round(float(faint.mean()), 5),
        "halo_ratio": round(float(halo.mean()), 5),
        "halo_pixel_count": int(halo.sum()),
        "content_ratio": round(float(content.mean()), 5),
        "content_bbox": bbox,
        "touches_edge": bool(touches_edge),
    }


def _add(issues: List[Issue], severity: str, code: str, message: str) -> None:
    issues.append(Issue(severity=severity, code=code, message=message))


def analyze_asset(path: Path, root: Path, config: QCConfig) -> AssetResult:
    path = Path(path)
    rel = os.path.relpath(path, root).replace(os.sep, "/")
    file_size = path.stat().st_size
    with Image.open(path) as im:
        im.load()
        fmt = (im.format or "").upper()
        mode = im.mode
        width, height = im.size
        has_alpha = mode in ("RGBA", "LA", "PA") or (mode == "P" and "transparency" in im.info)
        alpha = None
        if has_alpha:
            alpha = np.asarray(im.convert("RGBA"), dtype=np.uint8)[..., 3].copy()

    megapixels = width * height / 1_000_000.0
    issues: List[Issue] = []

    if fmt != "PNG" or path.suffix.lower() != ".png":
        _add(issues, "error", "not_png", f"file is {fmt or 'unknown format'} / {path.suffix or 'no extension'}, not a PNG")
    if not has_alpha:
        _add(
            issues,
            "error",
            "missing_alpha",
            f"no alpha channel (mode {mode}) — export the asset as a 32-bit RGBA PNG",
        )
    elif mode != "RGBA":
        _add(issues, "warning", "non_rgba_mode", f"PNG is mode {mode}; convert to 8-bit RGBA before upload")
    if megapixels < config.min_megapixels:
        _add(
            issues,
            "error",
            "low_resolution",
            f"{width}×{height} is {megapixels:.2f} MP, below the {config.min_megapixels:g} MP minimum",
        )
    if file_size > config.max_file_mb * 1024 * 1024:
        _add(
            issues,
            "warning",
            "large_file",
            f"file is {file_size / (1024 * 1024):.1f} MB, above the {config.max_file_mb:g} MB limit",
        )

    metrics = None
    if alpha is not None:
        metrics = alpha_metrics(alpha, config)
        opaque_ratio = metrics["opaque_ratio"]
        content_ratio = metrics["content_ratio"]
        if content_ratio == 0.0:
            _add(issues, "error", "empty_alpha", "image is fully transparent — nothing to submit")
        elif opaque_ratio > 0.995:
            _add(issues, "warning", "opaque_alpha", "alpha channel is fully opaque — the background was not removed")
        elif content_ratio < config.min_content_ratio:
            _add(
                issues,
                "warning",
                "low_content",
                f"only {content_ratio * 100:.2f}% of the canvas has content — check for excess transparent padding",
            )
        if content_ratio > 0.0 and opaque_ratio <= 0.995 and metrics["touches_edge"]:
            _add(issues, "warning", "content_touches_edge", "subject touches the canvas edge (may be cropped or unintended)")
        halo = metrics["halo_ratio"]
        if halo >= config.halo_error:
            _add(
                issues,
                "error",
                "halo_residue",
                f"{halo * 100:.2f}% of pixels are faint alpha (1–{config.halo_alpha_max}) more than "
                f"{config.halo_dilation_px}px from any solid area — leftover background haze",
            )
        elif halo >= config.halo_warn:
            _add(
                issues,
                "warning",
                "halo_residue",
                f"{halo * 100:.2f}% of pixels are faint alpha (1–{config.halo_alpha_max}) more than "
                f"{config.halo_dilation_px}px from any solid area — check for leftover background haze",
            )
        semi = metrics["semi_alpha_ratio"]
        if semi >= config.semi_alpha_error:
            _add(
                issues,
                "error",
                "translucent_area",
                f"{semi * 100:.1f}% of pixels are semi-transparent (alpha 1–254) — looks like a partly removed background",
            )
        elif semi >= config.semi_alpha_warn:
            _add(
                issues,
                "warning",
                "translucent_area",
                f"{semi * 100:.1f}% of pixels are semi-transparent (alpha 1–254) — check for leftover background or unintended soft shadows",
            )

    return AssetResult(
        path=rel,
        filename=path.name,
        width=width,
        height=height,
        megapixels=round(megapixels, 2),
        file_size_bytes=file_size,
        format=fmt,
        mode=mode,
        has_alpha=has_alpha,
        transparent_ratio=metrics["transparent_ratio"] if metrics else None,
        opaque_ratio=metrics["opaque_ratio"] if metrics else None,
        semi_alpha_ratio=metrics["semi_alpha_ratio"] if metrics else None,
        faint_alpha_ratio=metrics["faint_alpha_ratio"] if metrics else None,
        halo_ratio=metrics["halo_ratio"] if metrics else None,
        content_ratio=metrics["content_ratio"] if metrics else None,
        content_bbox=metrics["content_bbox"] if metrics else None,
        touches_edge=metrics["touches_edge"] if metrics else None,
        issues=issues,
    )


# ---------------------------------------------------------------------------
# Metadata validation
# ---------------------------------------------------------------------------


def _apply_metadata(asset: AssetResult, row: MetadataRow, config: QCConfig) -> None:
    keywords = row.keywords
    lowered = [k.lower() for k in keywords]
    duplicates = sorted({k for k in lowered if lowered.count(k) > 1})
    asset.metadata = {
        "title": row.title,
        "title_length": len(row.title),
        "keywords_count": len(keywords),
        "keywords": keywords,
        "category": row.category,
    }
    if not row.title:
        _add(asset.issues, "error", "title_missing", "metadata title is empty")
    else:
        if len(row.title) < config.title_min_chars:
            _add(asset.issues, "warning", "title_too_short", f"title has {len(row.title)} characters (minimum {config.title_min_chars})")
        if len(row.title) > config.title_max_chars:
            _add(asset.issues, "error", "title_too_long", f"title has {len(row.title)} characters (maximum {config.title_max_chars})")
    if len(keywords) < config.keywords_min:
        _add(asset.issues, "warning", "too_few_keywords", f"{len(keywords)} keywords (minimum {config.keywords_min})")
    if len(keywords) > config.keywords_max:
        _add(asset.issues, "error", "too_many_keywords", f"{len(keywords)} keywords (maximum {config.keywords_max})")
    if duplicates:
        _add(asset.issues, "warning", "duplicate_keywords", f"repeated keywords: {', '.join(duplicates)}")


def discover_assets(root: Path, config: QCConfig) -> List[Path]:
    root = Path(root)
    pattern = "**/*" if config.recursive else "*"
    found: List[Path] = []
    for p in sorted(root.glob(pattern)):
        if not p.is_file():
            continue
        if any(part.startswith(".") for part in p.relative_to(root).parts):
            continue
        if p.suffix.lower() in config.extensions:
            found.append(p)
    return found


def scan_assets(root: Path, config: Optional[QCConfig] = None, metadata: Optional[MetadataTable] = None) -> DatasetReport:
    """Analyse every PNG under ``root`` and validate against an optional metadata CSV."""

    root = Path(root)
    if not root.is_dir():
        raise NotADirectoryError(f"not a directory: {root}")
    config = config or QCConfig()

    assets: List[AssetResult] = []
    unreadable: List[dict] = []
    for path in discover_assets(root, config):
        try:
            assets.append(analyze_asset(path, root, config))
        except Exception as exc:  # noqa: BLE001 - keep scanning
            unreadable.append({"path": os.path.relpath(path, root).replace(os.sep, "/"), "error": str(exc)})

    metadata_info: dict = {"csv": None, "rows": 0, "matched": 0, "unknown_files": [], "parse_errors": []}
    duplicate_titles: Dict[str, List[str]] = {}

    if metadata is not None:
        metadata_info["csv"] = metadata.path
        metadata_info["rows"] = len(metadata.rows)
        metadata_info["parse_errors"] = list(metadata.errors)
        by_full = metadata.by_filename()
        by_base: Dict[str, List[MetadataRow]] = defaultdict(list)
        for row in metadata.rows:
            by_base[os.path.basename(row.filename)].append(row)

        matched_files = set()
        unmatched_assets: List[AssetResult] = []
        for asset in assets:
            row = by_full.get(asset.path)
            if row is None:
                candidates = by_base.get(asset.filename, [])
                if len(candidates) == 1:
                    row = candidates[0]
            if row is None:
                unmatched_assets.append(asset)
            else:
                matched_files.add(row.filename)
                _apply_metadata(asset, row, config)
        metadata_info["matched"] = len(assets) - len(unmatched_assets)

        for asset in unmatched_assets:
            _add(asset.issues, "warning", "missing_metadata", "no row for this file in the metadata CSV")
        metadata_info["unknown_files"] = sorted(
            {row.filename for row in metadata.rows if row.filename not in matched_files and os.path.basename(row.filename) not in {a.filename for a in assets}}
        )

        # duplicate titles across the dataset
        groups: Dict[str, List[AssetResult]] = defaultdict(list)
        for asset in assets:
            if asset.metadata and asset.metadata.get("title"):
                groups[asset.metadata["title"].strip().lower()].append(asset)
        for normalized, members in groups.items():
            if len(members) > 1:
                names = [m.path for m in members]
                duplicate_titles[members[0].metadata["title"]] = names
                for member in members:
                    others = ", ".join(n for n in names if n != member.path)
                    _add(member.issues, "warning", "duplicate_title", f"title is also used by {others}")

    metadata_info["duplicate_titles"] = len(duplicate_titles)
    return DatasetReport(
        root=str(root.resolve()),
        config=config,
        assets=assets,
        unreadable=unreadable,
        metadata_info=metadata_info,
        duplicate_titles=duplicate_titles,
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
