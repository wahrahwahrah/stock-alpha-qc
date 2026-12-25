"""Generate a synthetic stock-PNG dataset covering every alpha and metadata check.

All artwork is procedural (circles, rings, bars) — no real photos or third-party
assets. Files written to the target directory:

===========================  ==================================================
file                         intended finding
===========================  ==================================================
asset_ring_good.png          clean
asset_badge_good.png         clean artwork; metadata: too few + duplicate keywords
asset_lowres.png             800x600 -> error low_resolution; shares a title
asset_halo_edge.png          soft halo around the subject -> warning halo_residue
asset_haze_residue.png       faint alpha haze across the canvas -> error halo_residue;
                             metadata: title too long, too many keywords
asset_no_alpha.png           RGB PNG, no alpha channel -> error missing_alpha;
                             empty title
asset_opaque_alpha.png       RGBA but alpha is 255 everywhere -> warning opaque_alpha
asset_touches_edge.png       subject clipped by the canvas -> warning content_touches_edge;
                             no metadata row
asset_empty.png              fully transparent -> error empty_alpha; no metadata row
metadata.csv                 rows for the assets above plus one ghost row
===========================  ==================================================
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, List

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def _ring_shape(draw: ImageDraw.ImageDraw, w: int, h: int) -> None:
    cx, cy = w * 0.5, h * 0.5
    r = min(w, h) * 0.30
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(196, 92, 38, 255), width=int(r * 0.22))
    r2 = r * 0.55
    draw.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], fill=(52, 73, 94, 255))
    draw.line([(w * 0.18, h * 0.8), (w * 0.82, h * 0.2)], fill=(230, 190, 120, 255), width=int(min(w, h) * 0.035))
    for fx, fy in ((0.22, 0.25), (0.78, 0.75), (0.76, 0.26)):
        rr = min(w, h) * 0.045
        draw.ellipse([w * fx - rr, h * fy - rr, w * fx + rr, h * fy + rr], fill=(120, 144, 156, 255))


def _badge_shape(draw: ImageDraw.ImageDraw, w: int, h: int) -> None:
    m = w * 0.12
    draw.rounded_rectangle([m, m, w - m, h - m], radius=w * 0.12, fill=(38, 70, 83, 255))
    draw.ellipse([w * 0.28, h * 0.28, w * 0.72, h * 0.72], fill=(244, 162, 97, 255))
    star = [
        (0.5, 0.2), (0.58, 0.42), (0.8, 0.42), (0.62, 0.56), (0.69, 0.78),
        (0.5, 0.64), (0.31, 0.78), (0.38, 0.56), (0.2, 0.42), (0.42, 0.42),
    ]
    draw.polygon([(w * x, h * y) for x, y in star], fill=(231, 111, 81, 255))


def _edge_shape(draw: ImageDraw.ImageDraw, w: int, h: int) -> None:
    r = min(w, h) * 0.32
    draw.ellipse([-r * 0.4, h * 0.5 - r, r * 1.6, h * 0.5 + r], fill=(42, 157, 143, 255))  # clipped on the left
    draw.rectangle([w * 0.55, h - r * 0.8, w * 1.1, h * 1.0], fill=(233, 196, 106, 255))  # touches right + bottom


def render_shape(width: int, height: int, shape_fn, supersample: int = 2) -> Image.Image:
    """Draw a shape supersampled and downsample for clean anti-aliased edges."""

    big = Image.new("RGBA", (width * supersample, height * supersample), (0, 0, 0, 0))
    shape_fn(ImageDraw.Draw(big), width * supersample, height * supersample)
    return big.resize((width, height), Image.Resampling.LANCZOS)


def add_halo(img: Image.Image, strength: float = 0.5, blur_fraction: float = 0.006) -> Image.Image:
    """Blur the alpha channel into a soft fringe around the subject."""

    arr = np.asarray(img.convert("RGBA"), dtype=np.uint8).copy()
    alpha = arr[..., 3]
    radius = max(2.0, max(alpha.shape) * blur_fraction)
    blurred = Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(radius=radius))
    halo = np.asarray(blurred, dtype=np.float32) * strength
    arr[..., 3] = np.clip(np.maximum(alpha.astype(np.float32), halo), 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def add_haze(img: Image.Image, peak: int = 12) -> Image.Image:
    """Add faint (alpha <= 16) residual haze over a large area of the canvas."""

    arr = np.asarray(img.convert("RGBA"), dtype=np.uint8).copy()
    h, w = arr.shape[:2]
    haze_img = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(haze_img)
    draw.ellipse([w * 0.1, h * 0.1, w * 0.9, h * 0.9], fill=peak)
    haze_img = haze_img.filter(ImageFilter.GaussianBlur(radius=w * 0.02))
    haze = np.asarray(haze_img, dtype=np.float32)
    alpha = arr[..., 3].astype(np.float32)
    new_alpha = np.maximum(alpha, haze)
    haze_only = new_alpha > alpha
    arr[..., :3][haze_only] = 205
    arr[..., 3] = new_alpha.astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _flatten(img: Image.Image, background: tuple) -> Image.Image:
    canvas = Image.new("RGB", img.size, background)
    canvas.paste(img, (0, 0), img)
    return canvas


RING_TITLE = "Copper ring and slate disc abstract geometric logo element"
BADGE_TITLE = "Round badge with overlapping circles and a diagonal bar emblem"
HALO_TITLE = "Floating abstract ring with a soft glow for digital design projects"
OPAQUE_TITLE = "Dark rounded badge icon with layered circles for app and web design"
LOWRES_SHARED_TITLE = BADGE_TITLE
_LONG_TITLE_BASE = (
    "Detailed abstract emblem with concentric ring, slate disc, diagonal bar and soft edges "
    "for modern branding, presentation decks and editorial layouts in print and web. "
)
LONG_TITLE = (_LONG_TITLE_BASE * 2)[:210]
GHOST_TITLE = "Ghost asset missing from the folder placeholder title"

RING_KEYWORDS = [
    "abstract ring", "geometric shape", "copper circle", "slate disc", "logo element",
    "minimal design", "modern emblem", "brand mark", "circle icon", "graphic resource",
]
BADGE_KEYWORDS = ["badge", "emblem", "logo", "badge"]  # 4 entries, one repeated
HALO_KEYWORDS = [
    "abstract ring", "soft glow", "floating circle", "copper tone", "digital design",
    "geometric emblem", "layer element", "glow effect",
]
HAZE_KEYWORDS = [f"synthetic keyword {i:02d}" for i in range(1, 53)]  # 52 keywords
OPAQUE_KEYWORDS = ["badge icon", "dark badge", "rounded square", "app icon", "layered circles", "web design"]
GHOST_KEYWORDS = ["ghost", "missing file", "placeholder", "test asset", "catalog row", "metadata only"]


def generate_dataset(out_dir: Path) -> Dict[str, Path]:
    """Write the synthetic assets and metadata.csv into ``out_dir``."""

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written: Dict[str, Path] = {}

    ring = render_shape(2400, 1800, _ring_shape)
    badge = render_shape(2000, 2000, _badge_shape)

    def save(name: str, img: Image.Image, **kwargs) -> None:
        path = out / name
        img.save(path, format="PNG", **kwargs)
        written[name] = path

    save("asset_ring_good.png", ring)
    save("asset_badge_good.png", badge)
    save("asset_lowres.png", render_shape(800, 600, _ring_shape, supersample=3))

    halo = add_halo(render_shape(2400, 1800, _ring_shape), strength=0.35, blur_fraction=0.0025)
    save("asset_halo_edge.png", halo)

    haze = add_haze(render_shape(2400, 1800, _badge_shape))
    save("asset_haze_residue.png", haze)

    save("asset_no_alpha.png", _flatten(ring, (255, 255, 255)))  # RGB, no alpha channel

    opaque = _flatten(badge, (15, 23, 42)).convert("RGBA")  # alpha exists but is 255 everywhere
    save("asset_opaque_alpha.png", opaque)

    save("asset_touches_edge.png", render_shape(2400, 1800, _edge_shape))

    save("asset_empty.png", Image.new("RGBA", (2400, 1800), (0, 0, 0, 0)))

    rows: List[dict] = [
        {"filename": "asset_ring_good.png", "title": RING_TITLE, "keywords": RING_KEYWORDS, "category": "Abstract"},
        {"filename": "asset_badge_good.png", "title": BADGE_TITLE, "keywords": BADGE_KEYWORDS, "category": "Icons"},
        {"filename": "asset_lowres.png", "title": LOWRES_SHARED_TITLE, "keywords": RING_KEYWORDS, "category": "Abstract"},
        {"filename": "asset_halo_edge.png", "title": HALO_TITLE, "keywords": HALO_KEYWORDS, "category": "Abstract"},
        {"filename": "asset_haze_residue.png", "title": LONG_TITLE, "keywords": HAZE_KEYWORDS, "category": "Abstract"},
        {"filename": "asset_no_alpha.png", "title": "", "keywords": RING_KEYWORDS, "category": "Abstract"},
        {"filename": "asset_opaque_alpha.png", "title": OPAQUE_TITLE, "keywords": OPAQUE_KEYWORDS, "category": "Icons"},
        {"filename": "ghost_asset.png", "title": GHOST_TITLE, "keywords": GHOST_KEYWORDS, "category": "Icons"},
    ]
    csv_path = out / "metadata.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["filename", "title", "keywords", "category"])
        for row in rows:
            writer.writerow([row["filename"], row["title"], "; ".join(row["keywords"]), row["category"]])
    written["metadata.csv"] = csv_path
    return written


if __name__ == "__main__":  # pragma: no cover
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("synthetic-assets")
    files = generate_dataset(target)
    print(f"Wrote {len(files)} files to {target}")
