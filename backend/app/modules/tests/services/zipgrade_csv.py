"""ZipGrade results-CSV parser for the Test Portal.

ZipGrade's exported results CSV has one row per scanned student. Header names
vary a little by app version/export, so this parser resolves columns by a set of
tolerant aliases rather than fixed positions. The fields we need per row:

    prn      the best-guess Student ID / PRN for display + review
    id_candidates  every non-blank ID on the row (ExternalID, Student ID,
             ZipGradeID…), in preference order — the service matches whichever
             one is in the roster. Operators sometimes type a stream tag
             ("Integrated", "Regular") into ExternalID while the real PRN sits in
             ZipGradeID, so no single column can be trusted on its own.
    name     the student's name (display / review only)
    score    marks earned (ZipGrade already scored the sheet)
    total    possible marks (for reference / percent)
    percent  percent correct, if present
    raw      the original row dict, kept verbatim for audit / re-processing

Tune the alias lists below against the client's actual ZipGrade export if a
column isn't picked up.
"""

from __future__ import annotations

import csv
import io
from typing import Any

# Header aliases (compared lowercase, stripped — internal spaces are kept, so
# list both the spaced and un-spaced spellings). First match wins.
_PRN_ALIASES = [
    "student id", "studentid", "prn", "prn number", "prn no",
    "external id", "externalid", "id number",
]
# ZipGrade's own ID column. Many academies type the student's PRN as the Student
# ID on the bubble sheet, so ZipGrade stores it here while ExternalID stays
# blank — used as the PRN when the explicit PRN / ExternalID cell is empty.
_ZIPGRADE_ID_ALIASES = ["zipgradeid", "zipgrade id"]
_NAME_ALIASES = ["student name", "name", "full name"]
_FIRST_ALIASES = ["first name", "firstname"]
_LAST_ALIASES = ["last name", "lastname", "surname"]
# Spellings include ZipGrade's own CamelCase export headers (EarnedPts,
# PossiblePts, PercentCorrect) alongside the spaced variants.
_SCORE_ALIASES = [
    "earned points", "earnedpts", "points earned", "score", "marks",
    "marks obtained", "total earned",
]
_TOTAL_ALIASES = [
    "possible points", "possiblepts", "points possible", "total points",
    "total marks", "possible", "max points",
]
_PERCENT_ALIASES = [
    "percent correct", "percentcorrect", "percent", "percentage", "pct", "%",
]


class ZipGradeCsvError(ValueError):
    """The uploaded file isn't a readable ZipGrade results CSV."""


def _norm(s: str) -> str:
    return (s or "").strip().lstrip("﻿").lower()


def _pick(header_map: dict[str, str], aliases: list[str]) -> str | None:
    """Return the real header name whose normalized form matches an alias."""
    for alias in aliases:
        if alias in header_map:
            return header_map[alias]
    return None


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    s = str(value).strip().replace("%", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _id_columns(header_map: dict[str, str]) -> list[str]:
    """Every header that may carry a student identifier, in preference order:
    explicit PRN / Student ID / ExternalID columns first, ZipGradeID last."""
    cols: list[str] = []
    for alias in _PRN_ALIASES + _ZIPGRADE_ID_ALIASES:
        col = header_map.get(alias)
        if col and col not in cols:
            cols.append(col)
    return cols


def _clean_id(value: Any) -> str:
    """Normalise an ID cell: strip, and drop a spurious ``.0`` that spreadsheet
    round-trips add to numeric IDs (``2701503.0`` -> ``2701503``)."""
    s = str(value or "").strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s


def _id_candidates(raw: dict[str, Any], id_cols: list[str]) -> list[str]:
    out: list[str] = []
    for col in id_cols:
        v = _clean_id(raw.get(col))
        if v and v not in out:
            out.append(v)
    return out


def _best_prn(candidates: list[str]) -> str:
    """The ID to show when nothing matches the roster: prefer one containing a
    digit (a PRN / roll number) over a word like "Integrated" or "Regular"."""
    for c in candidates:
        if any(ch.isdigit() for ch in c):
            return c
    return candidates[0] if candidates else ""


def _row_name(raw, name_col, first_col, last_col) -> str:
    if name_col:
        return (raw.get(name_col) or "").strip()
    return " ".join(
        p for p in [
            (raw.get(first_col) or "").strip() if first_col else "",
            (raw.get(last_col) or "").strip() if last_col else "",
        ] if p
    ).strip()


def score_from_raw(raw: dict[str, Any]) -> tuple[float | None, float | None, float | None]:
    """Re-derive (score, total, percent) from a single stored raw ZipGrade row.

    Used when resolving a needs-review row: the original row was kept verbatim on
    ``TestImportReview.raw_row``, and resolving it to a student needs the marks
    back out without re-uploading the whole file. Resolves columns by the same
    aliases as :func:`parse_zipgrade_csv`."""
    header_map = {_norm(h): h for h in raw.keys() if h}
    score_col = _pick(header_map, _SCORE_ALIASES)
    total_col = _pick(header_map, _TOTAL_ALIASES)
    percent_col = _pick(header_map, _PERCENT_ALIASES)
    return (
        _to_float(raw.get(score_col)) if score_col else None,
        _to_float(raw.get(total_col)) if total_col else None,
        _to_float(raw.get(percent_col)) if percent_col else None,
    )


def parse_zipgrade_csv(content: bytes) -> list[dict[str, Any]]:
    """Parse ZipGrade results CSV bytes into normalized rows. Raises
    ``ZipGradeCsvError`` if the file has no header or no PRN column."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ZipGradeCsvError("CSV has no header row")

    # normalized-header -> original-header
    header_map = {_norm(h): h for h in reader.fieldnames if h}
    prn_col = _pick(header_map, _PRN_ALIASES)
    zip_col = _pick(header_map, _ZIPGRADE_ID_ALIASES)
    if not prn_col and not zip_col:
        raise ZipGradeCsvError(
            "Could not find a Student ID / PRN column in the CSV. "
            f"Columns seen: {', '.join(reader.fieldnames[:15])}"
        )
    name_col = _pick(header_map, _NAME_ALIASES)
    first_col = _pick(header_map, _FIRST_ALIASES)
    last_col = _pick(header_map, _LAST_ALIASES)
    score_col = _pick(header_map, _SCORE_ALIASES)
    total_col = _pick(header_map, _TOTAL_ALIASES)
    percent_col = _pick(header_map, _PERCENT_ALIASES)

    id_cols = _id_columns(header_map)

    rows: list[dict[str, Any]] = []
    for raw in reader:
        candidates = _id_candidates(raw, id_cols)
        prn = _best_prn(candidates)
        name = _row_name(raw, name_col, first_col, last_col)
        # Skip fully-blank trailing rows.
        if not prn and not name:
            continue
        rows.append({
            "prn": prn,
            "id_candidates": candidates,
            "name": name,
            "score": _to_float(raw.get(score_col)) if score_col else None,
            "total": _to_float(raw.get(total_col)) if total_col else None,
            "percent": _to_float(raw.get(percent_col)) if percent_col else None,
            "raw": dict(raw),
        })
    return rows


# ── Per-subject manual-marks CSV (Test Portal spec, Section 2) ────────────────
# A plain three-column file: Student Name, PRN Number, Marks Obtained. One file
# per subject. Reuses the same tolerant header aliases as the ZipGrade parser.


def parse_subject_marks_csv(content: bytes) -> list[dict[str, Any]]:
    """Parse a per-subject marks CSV (Name, PRN, Marks) into normalized rows:
    ``{prn, name, marks, raw}`` where ``marks`` is a float or None (blank/not a
    number). Raises ``ZipGradeCsvError`` if the header, PRN column, or marks
    column is missing (the spec's "reject a file that doesn't have the 3 columns").
    """
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ZipGradeCsvError("CSV has no header row")

    header_map = {_norm(h): h for h in reader.fieldnames if h}
    id_cols = _id_columns(header_map)
    marks_col = _pick(header_map, _SCORE_ALIASES)
    if not id_cols or not marks_col:
        raise ZipGradeCsvError(
            "The marks CSV needs a Student Name, a PRN, and a Marks Obtained "
            "column (a ZipGrade export works too). "
            f"Columns seen: {', '.join(reader.fieldnames[:15])}"
        )
    name_col = _pick(header_map, _NAME_ALIASES)
    first_col = _pick(header_map, _FIRST_ALIASES)
    last_col = _pick(header_map, _LAST_ALIASES)

    rows: list[dict[str, Any]] = []
    for raw in reader:
        candidates = _id_candidates(raw, id_cols)
        prn = _best_prn(candidates)
        name = _row_name(raw, name_col, first_col, last_col)
        marks_cell = raw.get(marks_col)
        # Skip fully-blank trailing rows.
        if not prn and not name and not (marks_cell or "").strip():
            continue
        rows.append({
            "prn": prn,
            "id_candidates": candidates,
            "name": name,
            "marks": _to_float(marks_cell),
            "raw": dict(raw),
        })
    return rows
