import json

import pytest
from PIL import Image

from stock_alpha_qc.analysis import QCConfig, analyze_asset, scan_assets
from stock_alpha_qc.metadata import load_metadata_csv
from stock_alpha_qc.report import render_html, write_html, write_json
from stock_alpha_qc.samples import generate_dataset


@pytest.fixture(scope="module")
def sample_dir(sample_assets_dir):
    return sample_assets_dir


@pytest.fixture(scope="module")
def sample_report(sample_dir):
    table = load_metadata_csv(sample_dir / "metadata.csv")
    return scan_assets(sample_dir, QCConfig(), table)


def by_name(report):
    return {a.filename: a for a in report.assets}


def codes(asset, severity=None):
    return {i.code for i in asset.issues if severity is None or i.severity == severity}


def test_dataset_findings(sample_report):
    assets = by_name(sample_report)
    assert sample_report.summary()["total"] == 9
    assert assets["asset_ring_good.png"].status == "clean"

    assert "low_resolution" in codes(assets["asset_lowres.png"], "error")
    assert "halo_residue" in codes(assets["asset_halo_edge.png"], "warning")
    assert assets["asset_halo_edge.png"].status == "warning"

    haze = assets["asset_haze_residue.png"]
    assert "halo_residue" in codes(haze, "error")
    assert "translucent_area" in codes(haze, "warning")
    assert "title_too_long" in codes(haze, "error")
    assert "too_many_keywords" in codes(haze, "error")

    no_alpha = assets["asset_no_alpha.png"]
    assert "missing_alpha" in codes(no_alpha, "error")
    assert "title_missing" in codes(no_alpha, "error")
    assert no_alpha.has_alpha is False and no_alpha.halo_ratio is None

    assert "opaque_alpha" in codes(assets["asset_opaque_alpha.png"], "warning")
    assert "content_touches_edge" in codes(assets["asset_touches_edge.png"], "warning")
    assert "missing_metadata" in codes(assets["asset_touches_edge.png"], "warning")
    assert "empty_alpha" in codes(assets["asset_empty.png"], "error")

    badge = assets["asset_badge_good.png"]
    assert "too_few_keywords" in codes(badge, "warning")
    assert "duplicate_keywords" in codes(badge, "warning")
    assert "duplicate_title" in codes(badge, "warning")
    assert structures_ok(assets["asset_ring_good.png"])


def structures_ok(asset):
    return asset.halo_ratio is not None and asset.content_bbox is not None and asset.metadata["keywords_count"] == 10


def test_dataset_level_metadata(sample_report):
    info = sample_report.metadata_info
    assert info["rows"] == 8
    assert info["matched"] == 7
    assert info["unknown_files"] == ["ghost_asset.png"]
    assert "Round badge with overlapping circles and a diagonal bar emblem" in sample_report.duplicate_titles
    assert set(sample_report.duplicate_titles[next(iter(sample_report.duplicate_titles))]) == {
        "asset_badge_good.png", "asset_lowres.png"
    }
    assert sample_report.overall_status == "fail"
    assert sample_report.summary()["duplicate_title_groups"] == 1


def test_summary_counts(sample_report):
    s = sample_report.summary()
    assert s["clean"] + s["warnings"] + s["errors"] == s["total"]
    assert s["clean"] == 1
    assert s["with_alpha_channel"] == 8
    assert s["max_halo_ratio"] == pytest.approx(0.10871, abs=0.001)


def test_scan_without_metadata(sample_dir, sample_report):
    report = scan_assets(sample_dir, QCConfig())
    assert report.metadata_info["csv"] is None
    assets = by_name(report)
    assert "missing_metadata" not in codes(assets["asset_touches_edge.png"])
    assert report.summary()["errors"] == sample_report.summary()["errors"]
    assert report.summary()["warnings"] < sample_report.summary()["warnings"]


def test_report_json_is_serialisable(sample_report):
    data = sample_report.to_dict()
    text = json.dumps(data)
    assert data["schema"] == "stock-alpha-qc/report@1"
    assert len(data["assets"]) == 9
    assert data["summary"]["total"] == 9
    assert json.loads(text) == data


def test_html_report(sample_report):
    html_text = render_html(sample_report, include_thumbnails=False)
    assert "<!DOCTYPE html>" in html_text
    assert "FAIL" in html_text
    assert "asset_haze_residue.png" in html_text
    assert "data:image/jpeg" not in html_text
    assert "http://" not in html_text and "https://" not in html_text
    assert html_text.count('class="card"') == sample_report.warning_count + sample_report.error_count
    with_thumbs = render_html(sample_report, include_thumbnails=True)
    assert "data:image/jpeg;base64," in with_thumbs


def test_write_reports(tmp_path, sample_report):
    jp = write_json(sample_report, tmp_path / "out" / "report.json")
    hp = write_html(sample_report, tmp_path / "out" / "report.html", include_thumbnails=False)
    assert jp.exists() and hp.exists()
    assert json.loads(jp.read_text())["summary"]["total"] == 9


def test_single_asset_thresholds(tmp_path):
    # 100x100 RGBA with a solid 20x20 square in the middle
    img = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    img.paste((200, 50, 50, 255), (40, 40, 60, 60))
    path = tmp_path / "dot.png"
    img.save(path)

    base = QCConfig(min_megapixels=0.001)
    clean = analyze_asset(path, tmp_path, base)
    assert clean.status == "clean"
    assert clean.content_bbox == [40, 40, 60, 60]

    small = analyze_asset(path, tmp_path, QCConfig(min_megapixels=1.0))
    assert "low_resolution" in codes(small, "error")
    tiny_file = analyze_asset(path, tmp_path, QCConfig(min_megapixels=0.001, max_file_mb=0.00001))
    assert "large_file" in codes(tiny_file, "warning")
    mostly = analyze_asset(path, tmp_path, QCConfig(min_megapixels=0.001, min_content_ratio=0.5))
    assert "low_content" in codes(mostly, "warning")
    edge_hit = analyze_asset(path, tmp_path, QCConfig(min_megapixels=0.001, halo_warn=0.0, halo_error=0.0))
    assert edge_hit.status == "error"  # halo_ratio is 0.0 and >= 0.0 -> flagged


def test_non_png_and_mode_variants(tmp_path):
    rgb = Image.new("RGB", (200, 200), (255, 255, 255))
    rgb_path = tmp_path / "flat.png"
    rgb.save(rgb_path)
    result = analyze_asset(rgb_path, tmp_path, QCConfig(min_megapixels=0.01))
    assert "missing_alpha" in codes(result, "error")

    la = Image.new("LA", (200, 200), (0, 0))
    la_path = tmp_path / "gray_alpha.png"
    la.save(la_path)
    result_la = analyze_asset(la_path, tmp_path, QCConfig(min_megapixels=0.01))
    assert "non_rgba_mode" in codes(result_la, "warning")

    jpeg_path = tmp_path / "not_png.png"
    Image.new("RGB", (200, 200), (10, 10, 10)).save(jpeg_path, format="JPEG")
    result_jpeg = analyze_asset(jpeg_path, tmp_path, QCConfig(min_megapixels=0.01))
    assert "not_png" in codes(result_jpeg, "error")


def test_unreadable_and_non_png_extensions_are_skipped(tmp_path):
    (tmp_path / "broken.png").write_bytes(b"not an image")
    Image.new("RGBA", (50, 50), (0, 0, 0, 0)).save(tmp_path / "ok.png")
    (tmp_path / "notes.txt").write_text("ignore")
    report = scan_assets(tmp_path, QCConfig(min_megapixels=0.0001))
    assert [a.filename for a in report.assets] == ["ok.png"]
    assert report.unreadable and report.unreadable[0]["path"] == "broken.png"
