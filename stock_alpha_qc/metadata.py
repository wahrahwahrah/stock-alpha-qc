"""Stock metadata CSV parsing and validation helpers."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

FILENAME_ALIASES = ("filename", "file", "file_name", "asset", "name", "file name")
TITLE_ALIASES = ("title", "description", "caption")
KEYWORD_ALIASES = ("keywords", "keyword", "tags", "keywords (comma separated)", "keywords (semicolon separated)")
CATEGORY_ALIASES = ("category", "categories")

_KEYWORD_SPLIT = re.compile(r"[;|,]")


@dataclass
class MetadataRow:
    filename: str
    title: str = ""
    keywords: List[str] = field(default_factory=list)
    category: str = ""
    line_number: int = 0


@dataclass
class MetadataTable:
    path: str
    rows: List[MetadataRow]
    columns: Dict[str, str]
    errors: List[str] = field(default_factory=list)

    def by_filename(self) -> Dict[str, MetadataRow]:
        return {row.filename: row for row in self.rows}


def _find_column(fieldnames: List[str], aliases: tuple) -> Optional[str]:
    lowered = {name.strip().lower(): name for name in fieldnames if name is not None}
    for alias in aliases:
        if alias in lowered:
            return lowered[alias]
    return None


def split_keywords(text: str) -> List[str]:
    return [part.strip() for part in _KEYWORD_SPLIT.split(text or "") if part.strip()]


def load_metadata_csv(path: str | Path) -> MetadataTable:
    """Load a metadata CSV with a filename column, a title column and a keywords column.

    Column names are matched case-insensitively against common aliases.
    Keywords may be separated by commas, semicolons or pipes.
    """

    path = Path(path)
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError(f"metadata CSV {path} has no header row")
        filename_col = _find_column(reader.fieldnames, FILENAME_ALIASES)
        title_col = _find_column(reader.fieldnames, TITLE_ALIASES)
        keyword_col = _find_column(reader.fieldnames, KEYWORD_ALIASES)
        category_col = _find_column(reader.fieldnames, CATEGORY_ALIASES)
        if filename_col is None:
            raise ValueError(
                f"metadata CSV {path} needs a filename column (one of: {', '.join(FILENAME_ALIASES[:4])})"
            )
        rows: List[MetadataRow] = []
        errors: List[str] = []
        for index, record in enumerate(reader, start=2):
            filename = (record.get(filename_col) or "").strip().replace("\\", "/")
            if not filename:
                errors.append(f"line {index}: empty filename")
                continue
            title = (record.get(title_col) or "").strip() if title_col else ""
            raw_keywords = (record.get(keyword_col) or "") if keyword_col else ""
            rows.append(
                MetadataRow(
                    filename=filename,
                    title=title,
                    keywords=split_keywords(raw_keywords),
                    category=(record.get(category_col) or "").strip() if category_col else "",
                    line_number=index,
                )
            )
    columns = {
        "filename": filename_col or "",
        "title": title_col or "",
        "keywords": keyword_col or "",
        "category": category_col or "",
    }
    return MetadataTable(path=str(path), rows=rows, columns=columns, errors=errors)
