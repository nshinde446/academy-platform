"""Compiled rank list exports (PRD §4.6): Excel = Overall sheet, one sheet per
subject, a Parameters sheet; PDF = A4 (landscape when many tests). Every output
carries the absent-mode label."""

from __future__ import annotations

import html
import io
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.modules.attendance.services.attendance_export_service import render_html_to_pdf

_HEAD_FILL = PatternFill("solid", fgColor="1F3A5F")
_TOP_FILL = PatternFill("solid", fgColor="FFF4CC")
_GREY = Font(italic=True, color="808080")


def _cell_text(c: dict) -> str | float:
    st = c.get("state")
    if st == "OK":
        return c["marks"]
    return {"AB": "AB", "NA": "—", "NO_MARK": "no mark"}.get(st, "")


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def safe_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")[:80] or "CompiledRankList"


def _sheet(ws, result: dict, title: str, tests: list[dict], rows: list[dict]) -> None:
    mode_a = result["mode"] == "A"
    ws.append([f"{result['batch']['name']} — {title}"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([result["mode_label"]])
    ws.append([result["tie_break"]])
    ws.append([])
    head = ["Rank", "Student", "Roll"] + [f"{t['name']} (/{_fmt(t['max'])})" for t in tests] + [
        "Total" if mode_a else "Total of attended", "Max applicable",
        "Percentage" if mode_a else "Average %", "Tests attended", "Remarks",
    ]
    ws.append(head)
    hr = ws.max_row
    for i in range(1, len(head) + 1):
        c = ws.cell(row=hr, column=i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = _HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for r in rows:
        line = [r["rank"] if r["rank"] is not None else "Unranked", r["name"], r["roll"] or ""]
        line += [_cell_text(c) for c in r["cells"]]
        line += [r["total"], r["max_applicable"], r["pct"], f"{r['attended']}/{r['conducted']}", r["remarks"] or ""]
        ws.append(line)
        rr = ws.max_row
        if r["rank"] in (1, 2, 3):
            for i in range(1, len(line) + 1):
                ws.cell(row=rr, column=i).fill = _TOP_FILL
        for j, c in enumerate(r["cells"]):
            if c.get("state") != "OK":
                ws.cell(row=rr, column=4 + j).font = _GREY
    ws.freeze_panes = ws.cell(row=hr + 1, column=3)
    widths = [7, 26, 12] + [12] * len(tests) + [14, 14, 12, 12, 40]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def xlsx(result: dict, list_name: str | None = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Overall"
    overall_tests = [{"name": t["name"], "max": t["max_marks"]} for t in result["tests"]]
    _sheet(ws, result, list_name or "Compiled rank list", overall_tests, result["overall"])
    by_id = {t["test_id"]: t for t in result["tests"]}
    for s in result.get("subjects", []):
        tests = []
        for tid in s["tests"]:
            t = by_id[tid]
            mx = next((x["max"] for x in t["subjects"] if x["subject"] == s["subject"]), None)
            tests.append({"name": t["name"], "max": mx})
        sw = wb.create_sheet(title=s["subject"][:31] or "Subject")
        _sheet(sw, result, f"{s['subject']} (subject rank)", tests, s["rows"])
    p = wb.create_sheet(title="Parameters")
    rows = [
        ("List", list_name or "(not saved)"),
        ("Batch", result["batch"]["name"]),
        ("Absent mode", result["mode_label"]),
        ("Mode set by", result.get("mode_source", "")),
        ("Minimum attendance to be ranked (mode B)", f"{_fmt(result['min_rank_attendance_pct'])}%"),
        ("Tie-break subject priority", ", ".join(result.get("priority_subjects") or []) or "—"),
        ("Tie-break rule", result["tie_break"]),
        ("Different max marks normalised (each test weighted equally)", "Yes" if result.get("normalised") else "No"),
        ("Period", f"{result['period'].get('from') or '—'} to {result['period'].get('to') or '—'}"),
        ("Generated", f"{result['generated_at']} by {result.get('generated_by', '—')}"),
        ("Engine version", result.get("engine_version", "")),
    ]
    for k, v in rows:
        p.append([k, v])
    p.append([])
    p.append(["Tests included", "Date", "Max marks"])
    for t in result["tests"]:
        p.append([t["name"], t["date"], t["max_marks"]])
    for t in result.get("excluded_tests", []):
        p.append([f"EXCLUDED: {t['name']}", t["date"], t["reason"]])
    p.column_dimensions["A"].width = 52
    p.column_dimensions["B"].width = 60
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_CSS = """
body{font-family:Arial,Helvetica,sans-serif;font-size:10px;color:#111}
h1{font-size:15px;margin:0 0 2px} .sub{color:#444;margin:0 0 2px}
.mode{display:inline-block;border:1px solid #111;padding:1px 6px;margin:4px 0;font-weight:bold}
table{border-collapse:collapse;width:100%;margin-top:6px}
th,td{border:1px solid #999;padding:2px 4px;text-align:center}
th{background:#e5e7eb} td.l{text-align:left}
tr.top td{font-weight:bold;background:#f3f4f6}
tr.unranked td{color:#555}
.ab{font-style:italic;color:#777}
h2{font-size:12px;margin:14px 0 2px;page-break-before:always}
.foot{margin-top:6px;color:#555}
"""


def _html_table(result: dict, tests: list[dict], rows: list[dict]) -> str:
    mode_a = result["mode"] == "A"
    th = "".join(f"<th>{html.escape(t['name'])}<br>/{_fmt(t['max'])}</th>" for t in tests)
    out = [
        "<table><thead><tr><th>Rank</th><th>Student</th>", th,
        f"<th>{'Total' if mode_a else 'Total (attended)'}</th><th>Max</th>",
        f"<th>{'%' if mode_a else 'Avg %'}</th><th>Attended</th><th>Remarks</th></tr></thead><tbody>",
    ]
    for r in rows:
        cls = "top" if r["rank"] in (1, 2, 3) else ("unranked" if r["status"] == "UNRANKED" else "")
        cells = "".join(
            f"<td>{_fmt(c['marks'])}</td>" if c.get("state") == "OK"
            else f"<td class='ab'>{html.escape(str(_cell_text(c)))}</td>"
            for c in r["cells"]
        )
        out.append(
            f"<tr class='{cls}'><td>{r['rank'] if r['rank'] is not None else 'Unranked'}</td>"
            f"<td class='l'>{html.escape(r['name'])}</td>{cells}"
            f"<td>{_fmt(r['total'])}</td><td>{_fmt(r['max_applicable'])}</td><td>{_fmt(r['pct'])}</td>"
            f"<td>{r['attended']}/{r['conducted']}</td><td class='l'>{html.escape(r['remarks'] or '')}</td></tr>"
        )
    out.append("</tbody></table>")
    return "".join(out)


def html_doc(result: dict, *, brand: str, list_name: str | None = None) -> str:
    period = result.get("period") or {}
    parts = [
        f"<h1>{html.escape(brand)} — {html.escape(list_name or 'Compiled rank list')}</h1>",
        f"<p class='sub'>{html.escape(result['batch']['name'])} · {len(result['tests'])} tests · "
        f"{html.escape(str(period.get('from') or '—'))} to {html.escape(str(period.get('to') or '—'))}</p>",
        f"<div class='mode'>{html.escape(result['mode_label'])}</div>",
        f"<p class='sub'>{html.escape(result['tie_break'])}</p>",
        _html_table(result, [{"name": t["name"], "max": t["max_marks"]} for t in result["tests"]], result["overall"]),
    ]
    by_id = {t["test_id"]: t for t in result["tests"]}
    for s in result.get("subjects", []):
        tests = [{"name": by_id[tid]["name"],
                  "max": next((x["max"] for x in by_id[tid]["subjects"] if x["subject"] == s["subject"]), None)}
                 for tid in s["tests"]]
        parts.append(f"<h2>{html.escape(s['subject'])} — subject rank · {html.escape(result['mode_label'])}</h2>")
        parts.append(_html_table(result, tests, s["rows"]))
    excl = result.get("excluded_tests") or []
    foot = f"Generated {html.escape(result['generated_at'][:16].replace('T', ' '))} UTC by {html.escape(result.get('generated_by', '—'))}."
    if excl:
        foot += " Excluded (no results): " + ", ".join(html.escape(e["name"]) for e in excl) + "."
    parts.append(f"<p class='foot'>{foot}</p>")
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{_CSS}</style></head><body>{''.join(parts)}</body></html>"


async def pdf(result: dict, *, brand: str, list_name: str | None = None) -> bytes:
    return await render_html_to_pdf(
        html_doc(result, brand=brand, list_name=list_name), landscape=len(result["tests"]) > 5
    )
