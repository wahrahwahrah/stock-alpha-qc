"""stock-alpha-qc: transparent-PNG quality control for stock asset submissions."""

from .analysis import QCConfig, AssetResult, analyze_asset, scan_assets

__version__ = "0.1.0"

__all__ = ["AssetResult", "QCConfig", "__version__", "analyze_asset", "scan_assets"]
