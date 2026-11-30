"""Read uploaded lead files (.csv, .xlsx) into rows of {header: text}."""

import csv
import io
from pathlib import PurePath

from openpyxl import load_workbook

MAX_ROWS = 50_000


class LeadFileError(ValueError):
    """The file as a whole cannot be imported (wrong type, empty, too big, bad headers)."""


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    # Excel stores phone numbers and IDs as floats: 4155550123.0 -> "4155550123".
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _check_headers(headers: list[str]) -> list[str]:
    cleaned = [h.strip() for h in headers]
    if not any(cleaned):
        raise LeadFileError("the first row must contain column headers")
    lowered = [h.lower() for h in cleaned if h]
    dupes = sorted({h for h in lowered if lowered.count(h) > 1})
    if dupes:
        raise LeadFileError(f"duplicate column headers: {', '.join(dupes)}")
    return cleaned


def _read_csv(data: bytes) -> list[dict[str, str]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise LeadFileError("CSV must be UTF-8 encoded") from exc
    reader = csv.reader(io.StringIO(text))
    try:
        headers = _check_headers(next(reader))
    except StopIteration as exc:
        raise LeadFileError("the file is empty") from exc
    rows = []
    for values in reader:
        if not any(v.strip() for v in values):
            continue
        rows.append(
            {h: (values[i].strip() if i < len(values) else "") for i, h in enumerate(headers) if h}
        )
    return rows


def _read_xlsx(data: bytes) -> list[dict[str, str]]:
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl raises several unrelated types for bad files
        raise LeadFileError("could not read the .xlsx file") from exc
    try:
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        try:
            headers = _check_headers([_cell_text(v) for v in next(it)])
        except StopIteration as exc:
            raise LeadFileError("the file is empty") from exc
        rows = []
        for values in it:
            cells = [_cell_text(v) for v in values]
            if not any(cells):
                continue
            rows.append(
                {h: (cells[i] if i < len(cells) else "") for i, h in enumerate(headers) if h}
            )
            if len(rows) > MAX_ROWS:
                break
        return rows
    finally:
        wb.close()


def read_lead_file(filename: str, data: bytes) -> list[dict[str, str]]:
    suffix = PurePath(filename).suffix.lower()
    if suffix == ".csv":
        rows = _read_csv(data)
    elif suffix == ".xlsx":
        rows = _read_xlsx(data)
    elif suffix == ".xls":
        raise LeadFileError("old .xls files are not supported: save the file as .xlsx and retry")
    else:
        raise LeadFileError(f"unsupported file type {suffix or '(none)'}: use .csv or .xlsx")
    if len(rows) > MAX_ROWS:
        raise LeadFileError(f"too many rows: the limit is {MAX_ROWS}")
    return rows
