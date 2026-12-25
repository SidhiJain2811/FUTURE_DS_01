from __future__ import annotations

import csv
import hashlib
import io
from pathlib import Path
from typing import Any, List, Optional, Tuple, Union

import pandas as pd

MAX_FILE_SIZE_MB = 50
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
SUPPORTED_EXTENSIONS = (".csv", ".xlsx", ".xls")


class DatasetLoadError(Exception):
    """Raised when an uploaded or local dataset cannot be parsed safely."""


def compute_fingerprint(file_bytes: bytes, file_name: str, sheet_name: Optional[str] = None) -> str:
    digest = hashlib.sha256(file_bytes).hexdigest()[:12]
    suffix = f":{sheet_name}" if sheet_name else ""
    return f"{file_name}:{len(file_bytes)}:{digest}{suffix}"


def _read_raw_bytes(source: Union[str, Path, Any]) -> Tuple[bytes, str]:
    if isinstance(source, (str, Path)):
        path = Path(source)
        if not path.exists():
            raise DatasetLoadError(f"File not found: {path.name}")
        data = path.read_bytes()
        name = path.name
    else:
        # Streamlit UploadedFile or file-like object
        name = getattr(source, "name", "uploaded_file")
        if hasattr(source, "getvalue"):
            data = source.getvalue()
        else:
            pos = source.tell() if hasattr(source, "tell") else None
            data = source.read()
            if pos is not None and hasattr(source, "seek"):
                source.seek(pos)
    if len(data) == 0:
        raise DatasetLoadError("The uploaded file is empty (0 bytes).")
    if len(data) > MAX_FILE_SIZE_BYTES:
        raise DatasetLoadError(
            f"File exceeds the {MAX_FILE_SIZE_MB} MB safety limit ({len(data) / (1024 * 1024):.1f} MB)."
        )
    return data, name


def validate_extension(file_name: str) -> str:
    ext = Path(file_name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(SUPPORTED_EXTENSIONS)
        raise DatasetLoadError(f"Unsupported file format '{ext or 'unknown'}'. Please upload one of: {allowed}.")
    return ext


def list_excel_sheets(file_bytes: bytes, ext: str) -> List[str]:
    engine = "openpyxl" if ext == ".xlsx" else "xlrd"
    try:
        with pd.ExcelFile(io.BytesIO(file_bytes), engine=engine) as xls:
            return list(xls.sheet_names)
    except Exception as exc:
        raise DatasetLoadError(f"Could not read Excel workbook structure: {exc}") from exc


def _sniff_csv_delimiter(sample_text: str) -> str:
    try:
        dialect = csv.Sniffer().sniff(sample_text, delimiters=[",", ";", "\t", "|"])
        return dialect.delimiter
    except csv.Error:
        return ","


def _parse_csv(file_bytes: bytes) -> pd.DataFrame:
    encodings = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
    last_error: Optional[Exception] = None

    for enc in encodings:
        try:
            text_sample = file_bytes[:16384].decode(enc, errors="strict")
        except UnicodeDecodeError as exc:
            last_error = exc
            continue

        if not text_sample.strip():
            raise DatasetLoadError("The CSV file contains no readable data.")

        delimiter = _sniff_csv_delimiter(text_sample)
        try:
            df = pd.read_csv(
                io.BytesIO(file_bytes),
                encoding=enc,
                sep=delimiter,
                low_memory=False,
                keep_default_na=True,
            )
            if df.columns.size == 0:
                raise DatasetLoadError("No columns were detected in this CSV file.")
            return df
        except pd.errors.EmptyDataError as exc:
            raise DatasetLoadError("The CSV file is empty or has no header row.") from exc
        except Exception as exc:
            last_error = exc

    raise DatasetLoadError(f"Failed to parse CSV file: {last_error}")


def _parse_excel(file_bytes: bytes, ext: str, sheet_name: Optional[str] = None) -> pd.DataFrame:
    engine = "openpyxl" if ext == ".xlsx" else "xlrd"
    target_sheet = sheet_name if sheet_name else 0
    try:
        df = pd.read_excel(io.BytesIO(file_bytes), engine=engine, sheet_name=target_sheet)
    except Exception as exc:
        raise DatasetLoadError(f"Failed to read Excel file: {exc}") from exc
    if df.columns.size == 0:
        raise DatasetLoadError("The selected Excel sheet has no columns.")
    return df


def _sanitize_headers(df: pd.DataFrame) -> pd.DataFrame:
    """Ensure column headers are unique non-empty strings."""
    cleaned_cols: List[str] = []
    seen: dict[str, int] = {}
    for idx, col in enumerate(df.columns):
        base = str(col).strip()
        if not base or base.lower().startswith("unnamed:"):
            base = f"Column_{idx + 1}"
        count = seen.get(base, 0)
        seen[base] = count + 1
        final = base if count == 0 else f"{base}_{count + 1}"
        cleaned_cols.append(final)
    out = df.copy()
    out.columns = cleaned_cols
    return out


def load_dataset(
    source: Union[str, Path, Any],
    sheet_name: Optional[str] = None,
) -> Tuple[pd.DataFrame, dict[str, Any]]:
    """
    Load a CSV or Excel dataset safely and return (DataFrame, metadata).
    """
    file_bytes, file_name = _read_raw_bytes(source)
    ext = validate_extension(file_name)

    available_sheets: List[str] = []
    selected_sheet: Optional[str] = None

    if ext == ".csv":
        df = _parse_csv(file_bytes)
    else:
        available_sheets = list_excel_sheets(file_bytes, ext)
        if not available_sheets:
            raise DatasetLoadError("The Excel workbook contains no sheets.")
        selected_sheet = sheet_name if sheet_name in available_sheets else available_sheets[0]
        df = _parse_excel(file_bytes, ext, selected_sheet)

    if len(df) == 0:
        raise DatasetLoadError("The file has headers, but contains 0 data rows.")

    df = _sanitize_headers(df)
    metadata = {
        "file_name": file_name,
        "extension": ext,
        "file_size_bytes": len(file_bytes),
        "file_size_label": _format_bytes(len(file_bytes)),
        "sheet_names": available_sheets,
        "selected_sheet": selected_sheet,
        "fingerprint": compute_fingerprint(file_bytes, file_name, selected_sheet),
        "raw_rows": int(len(df)),
        "raw_cols": int(len(df.columns)),
        "memory_mb": float(df.memory_usage(deep=True).sum() / (1024 * 1024)),
    }
    return df, metadata


def _format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"
