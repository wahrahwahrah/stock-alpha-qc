import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stock_alpha_qc.samples import generate_dataset  # noqa: E402


@pytest.fixture(scope="session")
def sample_assets_dir(tmp_path_factory):
    out = tmp_path_factory.mktemp("stock-shared") / "assets"
    generate_dataset(out)
    return out
