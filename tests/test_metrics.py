import numpy as np
import pytest
from PIL import Image, ImageDraw

from stock_alpha_qc.analysis import QCConfig, alpha_metrics, dilate
from stock_alpha_qc.metadata import load_metadata_csv, split_keywords


def test_dilate_grows_mask_by_one_pixel_per_iteration():
    mask = np.zeros((7, 7), dtype=bool)
    mask[3, 3] = True
    once = dilate(mask, 1)
    twice = dilate(mask, 2)
    assert once.sum() == 5  # centre + 4 neighbours
    assert twice.sum() == 13  # diamond of radius 2
    assert dilate(mask, 0).sum() == 1
    assert twice[5, 3] and not twice[6, 3]


def test_alpha_metrics_for_clean_soft_edge():
    # anti-aliased square: alpha 255 inside, 128 on the 1px border, 0 outside
    alpha = np.zeros((100, 100), dtype=np.uint8)
    alpha[20:80, 20:80] = 255
    alpha[20, 20:80] = 128
    alpha[79, 20:80] = 128
    alpha[20:80, 20] = 128
    alpha[20:80, 79] = 128
    metrics = alpha_metrics(alpha, QCConfig())
    assert metrics["transparent_ratio"] == pytest.approx(1 - 60 * 60 / 10000, abs=1e-4)
    assert metrics["content_ratio"] == pytest.approx(0.36)
    assert metrics["semi_alpha_ratio"] == pytest.approx((236) / 10000, abs=1e-4)
    assert metrics["halo_ratio"] == 0.0  # semi pixels sit right next to solid pixels
    assert metrics["content_bbox"] == [20, 20, 80, 80]
    assert metrics["touches_edge"] is False


def test_alpha_metrics_detects_far_haze_as_halo():
    alpha = np.zeros((100, 100), dtype=np.uint8)
    alpha[40:60, 40:60] = 255
    alpha[5:30, 5:30] = 8  # faint haze far from the solid square
    metrics = alpha_metrics(alpha, QCConfig())
    assert metrics["halo_ratio"] == pytest.approx(625 / 10000, abs=1e-4)
    assert metrics["faint_alpha_ratio"] == pytest.approx(625 / 10000, abs=1e-4)
    assert metrics["semi_alpha_ratio"] == pytest.approx(625 / 10000, abs=1e-4)


def test_alpha_metrics_all_transparent_and_full_canvas():
    empty = alpha_metrics(np.zeros((50, 50), dtype=np.uint8), QCConfig())
    assert empty["content_ratio"] == 0.0 and empty["content_bbox"] is None and empty["touches_edge"] is False
    full = alpha_metrics(np.full((50, 50), 255, dtype=np.uint8), QCConfig())
    assert full["opaque_ratio"] == 1.0 and full["touches_edge"] is True
    assert full["halo_ratio"] == 0.0 and full["semi_alpha_ratio"] == 0.0


def test_alpha_metrics_edge_touch_detection():
    alpha = np.zeros((60, 80), dtype=np.uint8)
    alpha[10:20, 0:15] = 255  # touches the left edge
    metrics = alpha_metrics(alpha, QCConfig())
    assert metrics["touches_edge"] is True
    assert metrics["content_bbox"] == [0, 10, 15, 20]


def test_split_keywords_accepts_commas_semicolons_and_pipes():
    assert split_keywords("a; b ; ;c") == ["a", "b", "c"]
    assert split_keywords("a, b|c") == ["a", "b", "c"]
    assert split_keywords("") == []


def test_load_metadata_csv_aliases_and_errors(tmp_path):
    csv_path = tmp_path / "meta.csv"
    csv_path.write_text(
        "File,Description,Tags\n"
        "a.png,\"Title one\",\"x; y; z\"\n"
        ",no filename,ignored\n"
        "b.png,,k1,k2\n",
        encoding="utf-8",
    )
    table = load_metadata_csv(csv_path)
    assert table.columns["filename"] == "File"
    assert table.columns["title"] == "Description"
    assert len(table.rows) == 2
    assert table.rows[0].keywords == ["x", "y", "z"]
    assert table.rows[1].title == ""
    assert table.errors == ["line 3: empty filename"]

    bad = tmp_path / "bad.csv"
    bad.write_text("title,keywords\nx,y\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_metadata_csv(bad)
