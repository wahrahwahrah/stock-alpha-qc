"""Contact sheets over white and black backgrounds (halos show up on one of the two)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Sequence

from PIL import Image, ImageDraw, ImageFont

from .analysis import AssetResult

STATUS_COLOURS = {"clean": (34, 197, 94), "warning": (245, 158, 11), "error": (239, 68, 68)}
SHEET_BG = {"white": (219, 226, 234), "black": (51, 65, 85)}
LABEL_COLOUR = {"white": (30, 41, 59), "black": (226, 232, 240)}


def _load_font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def _short(label: str, limit: int = 30) -> str:
    return label if len(label) <= limit else label[: limit - 3] + "..."


def build_contact_sheets(
    assets: Sequence[AssetResult],
    root: Path,
    out_dir: Path,
    *,
    tile: int = 320,
    cols: int = 5,
    label_height: int = 26,
    gap: int = 8,
    prefix: str = "contact",
) -> Dict[str, Path]:
    """Write ``<prefix>_white.jpg`` and ``<prefix>_black.jpg`` and return their paths.

    Each cell shows the asset composited on a white or black square so leftover
    haze, fringing or a missing alpha channel becomes visible; the dot in the
    top-right corner is green / amber / red for clean / warning / error.
    """

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    root = Path(root)
    if not assets:
        return {}
    cols = max(1, int(cols))
    tile = max(64, int(tile))
    font = _load_font(13)
    rows = math.ceil(len(assets) / cols)
    cell_h = tile + label_height
    sheet_w = cols * tile + (cols + 1) * gap
    sheet_h = rows * cell_h + (rows + 1) * gap

    paths: Dict[str, Path] = {}
    for bg_name, bg_rgb in (("white", (255, 255, 255)), ("black", (0, 0, 0))):
        sheet = Image.new("RGB", (sheet_w, sheet_h), SHEET_BG[bg_name])
        draw = ImageDraw.Draw(sheet)
        for index, asset in enumerate(assets):
            row, col = divmod(index, cols)
            x = gap + col * (tile + gap)
            y = gap + row * (cell_h + gap)
            draw.rectangle([x, y, x + tile - 1, y + tile - 1], fill=bg_rgb)
            try:
                with Image.open(root / asset.path) as im:
                    im = im.convert("RGBA")
                    padding = 16
                    scale = min((tile - padding) / im.width, (tile - padding) / im.height, 1.0)
                    size = (max(1, round(im.width * scale)), max(1, round(im.height * scale)))
                    thumb = im.resize(size, Image.Resampling.LANCZOS)
                    sheet.paste(thumb, (x + (tile - thumb.width) // 2, y + (tile - thumb.height) // 2), thumb)
            except Exception:  # noqa: BLE001 - keep the sheet building
                draw.text((x + 8, y + tile // 2), "unreadable", fill=LABEL_COLOUR[bg_name], font=font)
            draw.text((x + 2, y + tile + 4), _short(asset.filename), fill=LABEL_COLOUR[bg_name], font=font)
            dot = STATUS_COLOURS[asset.status]
            draw.ellipse([x + tile - 16, y + 7, x + tile - 5, y + 18], fill=dot, outline=(255, 255, 255), width=1)
        path = out_dir / f"{prefix}_{bg_name}.jpg"
        sheet.save(path, "JPEG", quality=88, optimize=True)
        paths[bg_name] = path
    return paths


def split_composite(im: Image.Image, width: int) -> Image.Image:
    """Resize ``im`` and composite it on a canvas that is white on the left and black on the right."""

    im = im.convert("RGBA")
    if im.width > width:
        height = max(1, round(im.height * width / im.width))
        im = im.resize((width, height), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (im.width, im.height), (255, 255, 255))
    ImageDraw.Draw(canvas).rectangle([im.width // 2, 0, im.width, im.height], fill=(0, 0, 0))
    canvas.paste(im, (0, 0), im)
    return canvas
