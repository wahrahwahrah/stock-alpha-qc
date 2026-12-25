import json

import pytest
from PIL import Image

from stock_alpha_qc.analysis import QCConfig, scan_assets
from stock_alpha_qc.cli import main
from stock_alpha_qc.contact import build_contact_sheets
from stock_alpha_qc.samples import generate_dataset


@pytest.fixture(scope="module")
def sample_dir(sample_assets_dir):
    return sample_assets_dir


def test_contact_sheets_created_with_expected_geometry(tmp_path, sample_dir):
    report = scan_assets(sample_dir, QCConfig())
    sheets = build_contact_sheets(report.assets, sample_dir, tmp_path / "sheets", tile=160, cols=3)
    assert set(sheets) == {"white", "black"}
    for bg, path in sheets.items():
        assert path.exists() and path.name == f"contact_{bg}.jpg"
        with Image.open(path) as im:
            # 3 columns, 9 assets -> 3 rows; tile 160 + label 26; gap 8
            assert im.width == 3 * 160 + 4 * 8
            assert im.height == 3 * (160 + 26) + 4 * 8
            assert im.mode == "RGB"


def test_contact_sheets_on_white_and_black_differ(tmp_path, sample_dir):
    report = scan_assets(sample_dir, QCConfig())
    sheets = build_contact_sheets(report.assets, sample_dir, tmp_path, tile=120, cols=3)
    with Image.open(sheets["white"]) as w, Image.open(sheets["black"]) as b:
        # the ring asset cell centre (first cell) is the cell background where transparent
        white_px = w.getpixel((8 + 6, 8 + 6))
        black_px = b.getpixel((8 + 6, 8 + 6))
        assert all(c >= 250 for c in white_px)  # JPEG tolerates a few levels
        assert all(c <= 6 for c in black_px)


def test_contact_sheets_empty_assets(tmp_path):
    assert build_contact_sheets([], tmp_path, tmp_path / "sheets") == {}


def test_scan_cli_with_all_outputs(tmp_path, sample_dir, capsys):
    out = tmp_path / "out"
    rc = main([
        "scan", str(sample_dir),
        "--csv", str(sample_dir / "metadata.csv"),
        "--json", str(out / "report.json"),
        "--html", str(out / "report.html"),
        "--sheets-dir", str(out / "sheets"),
        "--tile", "140", "--cols", "4",
    ])
    assert rc == 0
    text = capsys.readouterr().out
    assert "Scanned 9 PNG assets" in text
    assert "Status: FAIL" in text
    assert "asset_haze_residue.png" in text
    assert (out / "report.json").exists() and (out / "report.html").exists()
    assert (out / "sheets" / "contact_white.jpg").exists()
    assert (out / "sheets" / "contact_black.jpg").exists()
    data = json.loads((out / "report.json").read_text())
    assert data["summary"]["total"] == 9
    assert data["metadata"]["unknown_files"] == ["ghost_asset.png"]


def test_scan_cli_fail_on(tmp_path, sample_dir, capsys):
    main(["samples", str(tmp_path / "s")])
    capsys.readouterr()
    assert main(["scan", str(tmp_path / "s"), "--fail-on", "error"]) == 1
    assert main(["scan", str(tmp_path / "s"), "--fail-on", "warning"]) == 1
    capsys.readouterr()
    # clean dataset: one good ring asset only
    clean = tmp_path / "clean"
    clean.mkdir()
    Image.open(sample_dir / "asset_ring_good.png").save(clean / "ring.png")
    assert main(["scan", str(clean), "--fail-on", "warning"]) == 0
    assert "Status: PASS" in capsys.readouterr().out


def test_cli_samples_explain_and_errors(tmp_path, capsys):
    assert main(["samples", str(tmp_path / "s")]) == 0
    out = capsys.readouterr().out
    assert "Wrote 10 files" in out and "metadata.csv" in out

    assert main(["explain"]) == 0
    assert "halo_residue" in capsys.readouterr().out

    assert main(["scan", str(tmp_path / "missing")]) == 2
    assert "error:" in capsys.readouterr().err

    assert main(["scan", str(tmp_path / "s"), "--csv", str(tmp_path / "missing.csv")]) == 2
    assert "error:" in capsys.readouterr().err

    assert main(["scan", str(tmp_path / "s"), "--fail-on", "warning", "--csv", str(tmp_path / "s" / "metadata.csv"),
                 "--halo-warn", "0.9", "--halo-error", "0.95", "--no-thumbnails"]) == 1


def test_cli_without_metadata(tmp_path, capsys):
    main(["samples", str(tmp_path / "s")])
    capsys.readouterr()
    rc = main(["scan", str(tmp_path / "s"), "--json", str(tmp_path / "r.json")])
    assert rc == 0
    text = capsys.readouterr().out
    assert "Metadata:" not in text
    data = json.loads((tmp_path / "r.json").read_text())
    assert data["metadata"]["csv"] is None
