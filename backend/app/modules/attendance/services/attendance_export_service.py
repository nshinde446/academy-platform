"""Attendance report builders — Excel (openpyxl) and PDF (headless Chromium).

Pure builders: they take already-queried data (see daily_service) plus a
timezone for local time display, and return file bytes. The DB work lives in
the route. Three report scopes — individual student, single batch (register
matrix), all batches (summary + sheet per batch) — each in both formats.
"""

from __future__ import annotations

import base64
import calendar
import html
import io
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.modules.attendance.time_utils import get_tz

# The academy crest, shipped as a PNG asset and embedded as a data URI so the
# headless-Chromium PDF render is self-contained (no file server).
_LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "msa-logo.png"


@lru_cache(maxsize=1)
def _logo_data_uri() -> str:
    try:
        raw = _LOGO_PATH.read_bytes()
    except OSError:
        return ""
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")

# Cell fills for the register matrix (light, print-friendly).
_FILL = {
    "P": PatternFill("solid", fgColor="D7F0DB"),  # green
    "L": PatternFill("solid", fgColor="FCEFC7"),  # amber
    "A": PatternFill("solid", fgColor="F8D7DA"),  # red
}
_HEAD_FILL = PatternFill("solid", fgColor="EEF1F5")
_BOLD = Font(bold=True)
_CENTER = Alignment(horizontal="center")


def _fmt_time(dt: datetime | None, tz_name: str) -> str:
    if dt is None:
        return "—"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(get_tz(tz_name)).strftime("%H:%M")


def _period(start: date, end: date) -> str:
    return f"{start.isoformat()} to {end.isoformat()}"


def generated_stamp(tz_name: str) -> str:
    """The 'when this file was produced' line stamped on every report (requested
    by the institute — every download must carry its generation time)."""
    now = datetime.now(get_tz(tz_name))
    return f"Report generated {now.strftime('%Y-%m-%d %H:%M %Z')}"


def _xlsx_bytes(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── Excel ──────────────────────────────────────────────────────────────────


def student_xlsx(
    *, brand: str, student_name: str, start: date, end: date,
    summary: dict, timeline: list[Any], tz_name: str, generated: str = "",
) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"

    ws["A1"] = brand
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"Attendance report — {student_name}"
    ws["A3"] = _period(start, end)
    ws["A4"] = (
        f"Working days {summary['working_days']} · "
        f"Present {summary['present_days']} · "
        f"Absent {summary['absent_days']} · "
        f"{summary['attendance_pct']}%"
    )
    ws["A5"] = generated

    header_row = 6
    headers = ["Date", "In", "Out", "Status", "Sign-off"]
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(row=header_row, column=c, value=h)
        cell.font = _BOLD
        cell.fill = _HEAD_FILL

    rows = sorted(timeline, key=lambda r: r.attendance_date)
    for i, r in enumerate(rows, start=header_row + 1):
        ws.cell(row=i, column=1, value=r.attendance_date.isoformat())
        ws.cell(row=i, column=2, value=_fmt_time(r.first_in, tz_name))
        ws.cell(row=i, column=3, value=_fmt_time(r.last_out, tz_name))
        ws.cell(row=i, column=4, value=r.day_status)
        ws.cell(row=i, column=5, value=r.signoff)

    for c in range(1, 6):
        ws.column_dimensions[get_column_letter(c)].width = 14
    return _xlsx_bytes(wb)


def _fmt_dmy(d: date) -> str:
    """d/m/yyyy — matches the institute's shared biometric-report samples."""
    return f"{d.day}/{d.month}/{d.year}"


# Columns shared by both biometric summary reports (daywise-batchwise +
# batchwise-datewise) — they differ only in ordering, which the caller sets.
_BIO_HEADERS = [
    "Date", "Class", "Batch", "Total Enrolled",
    "Biometric Present", "Biometric Absent",
]


def biometric_summary_xlsx(
    *, brand: str, title: str, subtitle: str, rows: list[dict], generated: str = "",
) -> bytes:
    """One flat sheet: Date · Class · Batch · Total Enrolled · Biometric Present ·
    Biometric Absent. Used for both biometric summary reports (the rows are
    pre-ordered by the caller)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Biometric Attendance"

    ws["A1"] = brand
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = title
    ws["A2"].font = Font(bold=True, size=12)
    ws["A3"] = subtitle
    ws["A4"] = generated

    head = 5
    for c, h in enumerate(_BIO_HEADERS, start=1):
        cell = ws.cell(row=head, column=c, value=h)
        cell.font = _BOLD
        cell.fill = _HEAD_FILL
        cell.alignment = _CENTER
    for i, r in enumerate(rows, start=head + 1):
        ws.cell(row=i, column=1, value=_fmt_dmy(r["date"]))
        ws.cell(row=i, column=2, value=r["class_label"]).alignment = _CENTER
        ws.cell(row=i, column=3, value=r["batch_name"])
        ws.cell(row=i, column=4, value=r["total_enrolled"]).alignment = _CENTER
        ws.cell(row=i, column=5, value=r["present"]).alignment = _CENTER
        ws.cell(row=i, column=6, value=r["absent"]).alignment = _CENTER

    for c, w in enumerate((14, 8, 24, 15, 18, 18), start=1):
        ws.column_dimensions[get_column_letter(c)].width = w
    return _xlsx_bytes(wb)


def biometric_summary_html(
    *, brand: str, title: str, subtitle: str, rows: list[dict], generated: str = "",
) -> str:
    body_rows = "".join(
        f"<tr><td>{_esc(_fmt_dmy(r['date']))}</td>"
        f"<td class='c'>{_esc(r['class_label'])}</td>"
        f"<td>{_esc(r['batch_name'])}</td>"
        f"<td class='c'>{r['total_enrolled']}</td>"
        f"<td class='c'>{r['present']}</td>"
        f"<td class='c'>{r['absent']}</td></tr>"
        for r in rows
    )
    ths = "".join(f"<th>{_esc(h)}</th>" for h in _BIO_HEADERS)
    body = (
        f"<h1>{_esc(brand)} — {_esc(title)}</h1>"
        f"<p class='sub'>{_esc(subtitle)}</p>"
        f"<table><tr>{ths}</tr>{body_rows}</table>"
    )
    return _doc(body, generated)


def _write_matrix_sheet(
    ws, *, title_lines: list[str], matrix: dict, generated: str = "",
) -> None:
    # The generation stamp rides as an extra title line, so the header row (derived
    # from len(title_lines)) shifts with it automatically.
    if generated:
        title_lines = [*title_lines, generated]
    dates: list[date] = matrix["dates"]
    for i, line in enumerate(title_lines, start=1):
        ws.cell(row=i, column=1, value=line)
    ws.cell(row=1, column=1).font = Font(bold=True, size=13)

    head = len(title_lines) + 2
    ws.cell(row=head, column=1, value="#").font = _BOLD
    ws.cell(row=head, column=2, value="Student").font = _BOLD
    ws.cell(row=head, column=3, value="PRN").font = _BOLD
    for j, d in enumerate(dates):
        cell = ws.cell(row=head, column=4 + j, value=f"{d.day}/{d.month}")
        cell.font = _BOLD
        cell.alignment = _CENTER
        cell.fill = _HEAD_FILL
    pct_col = 4 + len(dates)
    # Present (P only) · Late (L) · Absent (A) · Total (working days) · %.
    ws.cell(row=head, column=pct_col, value="Present").font = _BOLD
    ws.cell(row=head, column=pct_col + 1, value="Late").font = _BOLD
    ws.cell(row=head, column=pct_col + 2, value="Absent").font = _BOLD
    ws.cell(row=head, column=pct_col + 3, value="Total").font = _BOLD
    ws.cell(row=head, column=pct_col + 4, value="%").font = _BOLD

    for r, srow in enumerate(matrix["students"], start=head + 1):
        ws.cell(row=r, column=1, value=r - head)
        ws.cell(row=r, column=2, value=srow["name"])
        ws.cell(row=r, column=3, value=srow["enrollment_number"] or "")
        for j, code in enumerate(srow["cells"]):
            cell = ws.cell(row=r, column=4 + j, value=code)
            cell.alignment = _CENTER
            if code in _FILL:
                cell.fill = _FILL[code]
        p_count = srow["cells"].count("P")
        l_count = srow["cells"].count("L")
        ws.cell(row=r, column=pct_col, value=p_count)
        ws.cell(row=r, column=pct_col + 1, value=l_count)
        ws.cell(row=r, column=pct_col + 2, value=srow["working_days"] - srow["present"])
        ws.cell(row=r, column=pct_col + 3, value=srow["working_days"])
        ws.cell(row=r, column=pct_col + 4, value=srow["attendance_pct"])

    totals_row = head + 1 + len(matrix["students"])
    ws.cell(row=totals_row, column=2, value="Present / day").font = _BOLD
    for j, n in enumerate(matrix["day_present"]):
        cell = ws.cell(row=totals_row, column=4 + j, value=n)
        cell.alignment = _CENTER
        cell.font = _BOLD

    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 12
    for j in range(len(dates)):
        ws.column_dimensions[get_column_letter(4 + j)].width = 4.5


def batch_xlsx(
    *, brand: str, batch_name: str, start: date, end: date, matrix: dict,
    generated: str = "",
) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Register"
    _write_matrix_sheet(
        ws,
        title_lines=[
            f"{brand} — {batch_name}",
            f"Attendance register · {_period(start, end)}",
            f"{matrix['student_count']} students · {len(matrix['dates'])} working days · P present / L late / A absent",
        ],
        matrix=matrix,
        generated=generated,
    )
    return _xlsx_bytes(wb)


def _month_year_label(start: date, end: date) -> str:
    """"October 2026" when the range is a full calendar month, else the explicit
    period — the header's "month and year" line for the Batch Month Grid."""
    full_month = (
        start.year == end.year and start.month == end.month
        and start.day == 1
        and end.day == calendar.monthrange(end.year, end.month)[1]
    )
    return start.strftime("%B %Y") if full_month else _period(start, end)


def batch_month_grid_xlsx(
    *, brand: str, batch_name: str, start: date, end: date, matrix: dict,
    generated: str = "",
) -> bytes:
    """Student Batch Month Grid (requirement §3) — the on-screen grid as Excel,
    titled "Batch Month Grid", with the header row frozen and cell values (not
    images). Reuses the shared matrix sheet writer so the look matches the other
    attendance reports."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Batch Month Grid"
    title_lines = [
        "Batch Month Grid",
        f"{brand} — {batch_name}",
        _month_year_label(start, end),
    ]
    _write_matrix_sheet(ws, title_lines=title_lines, matrix=matrix, generated=generated)
    # Freeze the title + header rows and the #/Student/PRN identity columns so the
    # day columns scroll under a fixed header. generated rides as an extra title
    # line inside _write_matrix_sheet, so account for it here.
    head = len(title_lines) + (1 if generated else 0) + 2
    ws.freeze_panes = ws.cell(row=head + 1, column=4)
    return _xlsx_bytes(wb)


def batch_month_grid_html(
    *, brand: str, batch_name: str, start: date, end: date, matrix: dict,
    generated: str = "",
) -> str:
    """Student Batch Month Grid as landscape PDF — same table as the register,
    titled "Batch Month Grid" with the batch name, month and year."""
    body = (
        f"<h1>Batch Month Grid</h1>"
        f"<p class='sub'>{_esc(brand)} — {_esc(batch_name)} · {_esc(_month_year_label(start, end))} · "
        f"{matrix['student_count']} students · {len(matrix['dates'])} working days "
        f"(P present / L late / A absent)</p>"
        f"{_matrix_table_html(matrix)}"
    )
    return _doc(body, generated)


def _safe_sheet_title(name: str, used: set[str]) -> str:
    # Excel sheet titles: <=31 chars, no []:*?/\
    clean = "".join(c for c in name if c not in '[]:*?/\\')[:31] or "Batch"
    base, n = clean, 1
    while clean in used:
        suffix = f" {n}"
        clean = base[: 31 - len(suffix)] + suffix
        n += 1
    used.add(clean)
    return clean


def all_batches_xlsx(
    *, brand: str, start: date, end: date,
    summaries: list[dict], matrices: dict[str, dict], batch_names: dict[str, str],
    generated: str = "",
) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = f"{brand} — all batches"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"Attendance summary · {_period(start, end)}"
    ws["A3"] = generated

    head = 4
    cols = ["Batch", "Code", "Students", "Working days", "Present", "Total", "Avg %"]
    for c, h in enumerate(cols, start=1):
        cell = ws.cell(row=head, column=c, value=h)
        cell.font = _BOLD
        cell.fill = _HEAD_FILL
    for i, s in enumerate(summaries, start=head + 1):
        ws.cell(row=i, column=1, value=s["batch_name"])
        ws.cell(row=i, column=2, value=s["batch_code"])
        ws.cell(row=i, column=3, value=s["student_count"])
        ws.cell(row=i, column=4, value=s["working_days"])
        ws.cell(row=i, column=5, value=s["present"])
        ws.cell(row=i, column=6, value=s["total_slots"])
        ws.cell(row=i, column=7, value=s["avg_pct"])
    ws.column_dimensions["A"].width = 24
    for c in range(2, 8):
        ws.column_dimensions[get_column_letter(c)].width = 13

    used = {"Summary"}
    for batch_id, matrix in matrices.items():
        name = batch_names.get(batch_id, "Batch")
        sheet = wb.create_sheet(_safe_sheet_title(name, used))
        _write_matrix_sheet(
            sheet,
            title_lines=[name, f"Register · {_period(start, end)}"],
            matrix=matrix,
            generated=generated,
        )
    return _xlsx_bytes(wb)


def daily_ledger_xlsx(
    *, brand: str, start: date, end: date, ledger: list[dict], tz_name: str,
    generated: str = "",
) -> bytes:
    """The immutable all-students daily ledger — one row per student per day with
    a record, batch-independent (see daily_service.daily_ledger). The Batch column
    is the student's current batch (a convenience label, not part of the day fact)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Daily ledger"

    ws["A1"] = f"{brand} — daily attendance ledger"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = _period(start, end)
    students = len({r["student_id"] for r in ledger})
    ws["A3"] = f"{students} students · {len(ledger)} day records"
    ws["A4"] = generated

    head = 5
    headers = ["#", "Student", "PRN", "Date", "In", "Out", "Status", "Sign-off", "Batch"]
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(row=head, column=c, value=h)
        cell.font = _BOLD
        cell.fill = _HEAD_FILL

    for i, r in enumerate(ledger, start=1):
        row = head + i
        ws.cell(row=row, column=1, value=i)
        ws.cell(row=row, column=2, value=r["name"])
        ws.cell(row=row, column=3, value=r["enrollment_number"] or "")
        ws.cell(row=row, column=4, value=r["attendance_date"].isoformat())
        ws.cell(row=row, column=5, value=_fmt_time(r["first_in"], tz_name))
        ws.cell(row=row, column=6, value=_fmt_time(r["last_out"], tz_name))
        ws.cell(row=row, column=7, value=r["day_status"])
        ws.cell(row=row, column=8, value=r["signoff"])
        ws.cell(row=row, column=9, value=r.get("batch_name") or "")

    ws.column_dimensions["B"].width = 24
    for col in ("C", "D", "E", "F", "G", "H"):
        ws.column_dimensions[col].width = 12
    ws.column_dimensions["I"].width = 18
    return _xlsx_bytes(wb)


# ── PDF (HTML -> headless Chromium) ─────────────────────────────────────────

_PDF_CSS = """
@page { margin: 12mm 10mm; }
* { box-sizing: border-box; }
body { font-family: -apple-system, "Segoe UI", Arial, sans-serif; color:#111; font-size: 10pt; margin:0; }
h1 { font-size: 15pt; margin: 0; }
.sub { color:#555; font-size: 9pt; margin: 2pt 0 10pt; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid #ccc; padding: 3pt 5pt; font-size: 8.5pt; text-align: left; }
th { background: #eef1f5; }
td.c { text-align: center; }
.P { background:#d7f0db; } .L { background:#fcefc7; } .A { background:#f8d7da; }
.E { background:#e0e7ff; } /* exception — scanned outside the scheduled window */
.tot td { font-weight: 700; background:#f4f6f9; }
"""


def _doc(body: str, generated: str = "") -> str:
    foot = (
        f"<p class='sub genstamp'>{html.escape(generated)}</p>" if generated else ""
    )
    return (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<style>{_PDF_CSS}</style></head><body>{body}{foot}</body></html>"
    )


def _esc(v: Any) -> str:
    return html.escape(str(v))


def _status_class(day_status: str | None) -> str:
    """PDF cell tint class: P present / L late / E exception / A absent."""
    if day_status == "PRESENT":
        return "c P"
    if day_status == "LATE":
        return "c L"
    if day_status == "EXCEPTION":
        return "c E"
    return "c A"


def student_html(
    *, brand: str, student_name: str, start: date, end: date,
    summary: dict, timeline: list[Any], tz_name: str, generated: str = "",
) -> str:
    rows = sorted(timeline, key=lambda r: r.attendance_date)
    body = [
        f"<h1>{_esc(brand)}</h1>",
        f"<p class='sub'>Attendance — {_esc(student_name)} · {_period(start, end)}<br>"
        f"Working days {summary['working_days']} · Present {summary['present_days']} · "
        f"Absent {summary['absent_days']} · <b>{summary['attendance_pct']}%</b></p>",
        "<table><tr><th>Date</th><th>In</th><th>Out</th><th>Status</th><th>Sign-off</th></tr>",
    ]
    for r in rows:
        body.append(
            f"<tr><td>{_esc(r.attendance_date.isoformat())}</td>"
            f"<td>{_esc(_fmt_time(r.first_in, tz_name))}</td>"
            f"<td>{_esc(_fmt_time(r.last_out, tz_name))}</td>"
            f"<td>{_esc(r.day_status)}</td><td>{_esc(r.signoff)}</td></tr>"
        )
    body.append("</table>")
    return _doc("".join(body), generated)


def _matrix_table_html(matrix: dict) -> str:
    dates = matrix["dates"]
    head = "".join(f"<th class='c'>{d.day}/{d.month}</th>" for d in dates)
    parts = [
        f"<table><tr><th>#</th><th>PRN</th><th>Student</th>{head}"
        f"<th>P</th><th>L</th><th>Ab</th><th>Tot</th><th>%</th></tr>"
    ]
    for i, s in enumerate(matrix["students"], start=1):
        cells = "".join(
            f"<td class='c {c}'>{c}</td>" for c in s["cells"]
        )
        p_count = s["cells"].count("P")
        l_count = s["cells"].count("L")
        absent = s["working_days"] - s["present"]
        parts.append(
            f"<tr><td>{i}</td><td>{_esc(s['enrollment_number'] or '')}</td>"
            f"<td>{_esc(s['name'])}</td>{cells}"
            f"<td class='c'>{p_count}</td><td class='c'>{l_count}</td>"
            f"<td class='c'>{absent}</td><td class='c'>{s['working_days']}</td>"
            f"<td class='c'>{s['attendance_pct']}</td></tr>"
        )
    tot = "".join(f"<td class='c'>{n}</td>" for n in matrix["day_present"])
    parts.append(
        f"<tr class='tot'><td></td><td></td><td>Present / day</td>{tot}"
        f"<td></td><td></td><td></td><td></td><td></td></tr>"
    )
    parts.append("</table>")
    return "".join(parts)


def batch_html(
    *, brand: str, batch_name: str, start: date, end: date, matrix: dict,
    generated: str = "",
) -> str:
    body = (
        f"<h1>{_esc(brand)} — {_esc(batch_name)}</h1>"
        f"<p class='sub'>Attendance register · {_period(start, end)} · "
        f"{matrix['student_count']} students · {len(matrix['dates'])} working days "
        f"(P present / L late / A absent)</p>"
        f"{_matrix_table_html(matrix)}"
    )
    return _doc(body, generated)


def all_batches_html(
    *, brand: str, start: date, end: date, summaries: list[dict],
    generated: str = "",
) -> str:
    rows = "".join(
        f"<tr><td>{_esc(s['batch_name'])}</td><td>{_esc(s['batch_code'])}</td>"
        f"<td class='c'>{s['student_count']}</td><td class='c'>{s['working_days']}</td>"
        f"<td class='c'>{s['present']}</td><td class='c'>{s['total_slots']}</td>"
        f"<td class='c'>{s['avg_pct']}</td></tr>"
        for s in summaries
    )
    body = (
        f"<h1>{_esc(brand)} — all batches</h1>"
        f"<p class='sub'>Attendance summary · {_period(start, end)}</p>"
        f"<table><tr><th>Batch</th><th>Code</th><th>Students</th><th>Working days</th>"
        f"<th>Present</th><th>Total</th><th>Avg %</th></tr>{rows}</table>"
    )
    return _doc(body, generated)


def daily_ledger_html(
    *, brand: str, start: date, end: date, ledger: list[dict], tz_name: str,
    generated: str = "",
) -> str:
    students = len({r["student_id"] for r in ledger})
    rows = "".join(
        f"<tr><td class='c'>{i}</td><td>{_esc(r['name'])}</td>"
        f"<td>{_esc(r['enrollment_number'] or '')}</td>"
        f"<td>{_esc(r['attendance_date'].isoformat())}</td>"
        f"<td class='c'>{_esc(_fmt_time(r['first_in'], tz_name))}</td>"
        f"<td class='c'>{_esc(_fmt_time(r['last_out'], tz_name))}</td>"
        f"<td class='{_status_class(r['day_status'])}'>{_esc(r['day_status'])}</td>"
        f"<td>{_esc(r['signoff'])}</td>"
        f"<td>{_esc(r.get('batch_name') or '')}</td></tr>"
        for i, r in enumerate(ledger, start=1)
    )
    body = (
        f"<h1>{_esc(brand)} — daily attendance ledger</h1>"
        f"<p class='sub'>{_period(start, end)} · {students} students · "
        f"{len(ledger)} day records</p>"
        f"<table><tr><th>#</th><th>Student</th><th>PRN</th><th>Date</th>"
        f"<th>In</th><th>Out</th><th>Status</th><th>Sign-off</th><th>Batch</th></tr>"
        f"{rows}</table>"
    )
    return _doc(body, generated)


# ── Day report (single day, single batch — matches the shared sample PDF) ────

_VENDOR = "EduPulse Technologies"

_DAY_PDF_CSS = """
@page { margin: 12mm 10mm; }
* { box-sizing: border-box; }
body { font-family: -apple-system, "Segoe UI", Arial, sans-serif; color:#111; font-size:10pt; margin:0; }
.brandbar { display:flex; align-items:center; gap:12px; border-bottom:2px solid #003464; padding-bottom:10px; }
.brandbar img { width:52px; height:52px; }
.brandbar h1 { font-size:20pt; margin:0; color:#003464; font-weight:800; }
.meta { display:flex; justify-content:space-between; background:#f4f6f9; border:1px solid #dde3ea; border-left:3px solid #003464; padding:7pt 10pt; margin:10px 0; font-size:9.5pt; }
.tiles { display:flex; gap:8px; margin-bottom:10px; }
.tile { flex:1; text-align:center; border:1px solid #e3e8ee; border-radius:6px; padding:8pt; }
.tile .n { font-size:20pt; font-weight:800; }
.tile.total .n { color:#003464; } .tile.present .n { color:#137a52; } .tile.absent .n { color:#c0392b; }
.tile .l { font-size:8pt; color:#666; text-transform:uppercase; letter-spacing:.04em; }
table { border-collapse:collapse; width:100%; }
th, td { border:1px solid #d7dde4; padding:4pt 6pt; font-size:9pt; text-align:left; }
th { background:#0f2947; color:#fff; font-weight:700; }
tr:nth-child(even) td { background:#f7f9fb; }
td.c { text-align:center; }
.st-present { color:#137a52; font-weight:700; }
.st-absent { color:#c0392b; font-weight:700; }
.st-late { color:#b9770e; font-weight:700; }
.st-exception { color:#4f46e5; font-weight:700; }
.manual { display:inline-block; margin-left:4px; font-size:7pt; color:#003464; border:1px solid #003464; border-radius:3px; padding:0 3px; vertical-align:middle; }
.footer { margin-top:12px; background:#f4f6f9; text-align:center; padding:7pt; font-size:9.5pt; border-radius:4px; }
.credit { text-align:right; color:#888; font-size:8pt; font-style:italic; margin-top:6px; }
"""


def _fmt_day_long(d: date) -> str:
    return d.strftime("%d %B %Y").lstrip("0")


def _day_counts(rows: list[dict]) -> tuple[int, int, int, float]:
    total = len(rows)
    present = sum(1 for r in rows if r["mark"] == "P")
    absent = total - present
    pct = round(present / total * 100, 1) if total else 0.0
    return total, present, absent, pct


def _status_cell(row: dict) -> str:
    ds = row.get("day_status")
    manual = "<span class='manual'>Manual</span>" if row.get("source") == "MANUAL" else ""
    if ds == "PRESENT" or ds == "LATE":
        cls = "st-late" if ds == "LATE" else "st-present"
        label = "Late" if ds == "LATE" else "Present"
        return f"<span class='{cls}'>{label}</span>{manual}"
    if ds == "EXCEPTION":
        return f"<span class='st-exception'>Exception</span>{manual}"
    return f"<span class='st-absent'>Absent</span>{manual}"


def day_report_html(
    *, brand: str, batch_name: str, day: date, rows: list[dict], tz_name: str,
    generated: str = "",
) -> str:
    total, present, absent, pct = _day_counts(rows)
    logo = _logo_data_uri()
    logo_html = f"<img src='{logo}' alt=''>" if logo else ""
    body = [
        f"<div class='brandbar'>{logo_html}<h1>{_esc(brand)}</h1></div>",
        f"<div class='meta'><span><b>Batch:</b> {_esc(batch_name)}</span>"
        f"<span><b>Date:</b> {_esc(_fmt_day_long(day))}</span>"
        f"<span><b>Generated:</b> {_esc(generated or _VENDOR)}</span></div>",
        "<div class='tiles'>"
        f"<div class='tile total'><div class='n'>{total}</div><div class='l'>Total Students</div></div>"
        f"<div class='tile present'><div class='n'>{present}</div><div class='l'>Present</div></div>"
        f"<div class='tile absent'><div class='n'>{absent}</div><div class='l'>Absent</div></div>"
        "</div>",
        "<table><tr><th>Sr. No.</th><th>PRN</th><th>Student Name</th><th>RFID</th>"
        "<th>In Time</th><th>Out Time</th><th>Status</th></tr>",
    ]
    for i, r in enumerate(rows, start=1):
        body.append(
            f"<tr><td class='c'>{i}</td>"
            f"<td>{_esc(r.get('enrollment_number') or '—')}</td>"
            f"<td>{_esc(r['name'])}</td>"
            f"<td>{_esc(r.get('rfid_number') or '—')}</td>"
            f"<td class='c'>{_esc(_fmt_time(r.get('first_in'), tz_name))}</td>"
            f"<td class='c'>{_esc(_fmt_time(r.get('last_out'), tz_name))}</td>"
            f"<td>{_status_cell(r)}</td></tr>"
        )
    body.append("</table>")
    body.append(
        f"<div class='footer'>Total Present: <b>{present}</b> | "
        f"Total Absent: <b>{absent}</b> | Attendance: <b>{pct}%</b></div>"
    )
    body.append(f"<div class='credit'>Powered by {_VENDOR}</div>")
    return (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<style>{_DAY_PDF_CSS}</style></head><body>{''.join(body)}</body></html>"
    )


def day_report_xlsx(
    *, brand: str, batch_name: str, day: date, rows: list[dict], tz_name: str,
    generated: str = "",
) -> bytes:
    total, present, absent, pct = _day_counts(rows)
    wb = Workbook()
    ws = wb.active
    ws.title = "Day report"

    ws["A1"] = brand
    ws["A1"].font = Font(bold=True, size=14, color="003464")
    stamp = f"  ·  {generated}" if generated else ""
    ws["A2"] = f"Batch: {batch_name}  ·  Date: {_fmt_day_long(day)}{stamp}"
    ws["A3"] = f"Total {total}  ·  Present {present}  ·  Absent {absent}  ·  {pct}%"

    head = 5
    headers = ["Sr. No.", "PRN", "Student Name", "RFID", "In Time", "Out Time", "Status"]
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(row=head, column=c, value=h)
        cell.font = _BOLD
        cell.fill = _HEAD_FILL

    for i, r in enumerate(rows, start=1):
        row = head + i
        status = "Absent"
        if r.get("day_status") in ("PRESENT", "LATE"):
            status = "Late" if r["day_status"] == "LATE" else "Present"
        elif r.get("day_status") == "EXCEPTION":
            status = "Exception"
        if r.get("source") == "MANUAL":
            status += " (Manual)"
        ws.cell(row=row, column=1, value=i)
        ws.cell(row=row, column=2, value=r.get("enrollment_number") or "")
        ws.cell(row=row, column=3, value=r["name"])
        ws.cell(row=row, column=4, value=r.get("rfid_number") or "")
        ws.cell(row=row, column=5, value=_fmt_time(r.get("first_in"), tz_name))
        ws.cell(row=row, column=6, value=_fmt_time(r.get("last_out"), tz_name))
        ws.cell(row=row, column=7, value=status)

    foot = head + len(rows) + 2
    ws.cell(row=foot, column=1,
            value=f"Total Present: {present} | Total Absent: {absent} | Attendance: {pct}%").font = _BOLD
    ws.cell(row=foot + 1, column=1, value=f"Powered by {_VENDOR}")

    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 24
    for col in ("D", "E", "F", "G"):
        ws.column_dimensions[col].width = 12
    return _xlsx_bytes(wb)


async def render_html_to_pdf(doc_html: str, *, landscape: bool = False, footer_html: str | None = None) -> bytes:
    """Headless Chromium HTML -> PDF (same engine as the paper PDFs).

    ``footer_html`` (optional) is a Chromium footer template; it may use
    ``<span class="pageNumber"></span>`` / ``totalPages`` for page numbers."""
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox"])
        try:
            page = await browser.new_page()
            await page.set_content(doc_html, wait_until="networkidle")
            extra = {}
            if footer_html:
                extra = {"display_header_footer": True, "header_template": "<span></span>",
                         "footer_template": footer_html}
            return await page.pdf(
                format="A4",
                landscape=landscape,
                print_background=True,
                margin={"top": "12mm", "right": "10mm", "bottom": "16mm" if footer_html else "12mm", "left": "10mm"},
                **extra,
            )
        finally:
            await browser.close()
