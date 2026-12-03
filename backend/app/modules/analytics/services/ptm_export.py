"""PTM report PDF (PRD §5.6): A4 portrait, mirrors the Parent View, built ONLY
from the server-redacted parent view. Charts are static inline SVG and
black-and-white safe (dash patterns, marker shapes and hatching — never colour
alone). One student per page group; an optional cover page for batch prints."""

from __future__ import annotations

import html
from datetime import date, datetime

from app.modules.attendance.services.attendance_export_service import render_html_to_pdf


def _e(v) -> str:
    return html.escape("" if v is None else str(v))


def _d(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        return date.fromisoformat(iso[:10]).strftime("%d %b %Y")
    except ValueError:
        return iso


def _n(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _pct(v) -> str:
    return "N/A" if v is None else f"{v:.1f}%"


# ── SVG charts ──────────────────────────────────────────────────────────────


def svg_lines(labels: list[str], series: list[dict], *, width: int = 680, height: int = 190,
              bars: list[float | None] | None = None, bar_name: str | None = None) -> str:
    """0–100 % line chart. Each series: {name, values, dash, marker: circle|square}.
    ``None`` values show as "AB" on the axis instead of a point (never as 0).
    Optional hatched bars (e.g. weekly class attendance) behind the lines."""
    n = len(labels)
    if n == 0:
        return "<p class='muted'>No data to chart.</p>"
    left, right, top, bottom = 34, 10, 10, 34
    pw, ph = width - left - right, height - top - bottom
    step = pw / max(n, 1)

    def x(i: int) -> float:
        return left + step * (i + 0.5)

    def y(v: float) -> float:
        return top + ph * (1 - max(0.0, min(100.0, v)) / 100)

    out = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' "
           f"viewBox='0 0 {width} {height}' font-family='Arial' font-size='9'>",
           "<defs><pattern id='hatch' width='5' height='5' patternUnits='userSpaceOnUse' "
           "patternTransform='rotate(45)'><line x1='0' y1='0' x2='0' y2='5' stroke='#555' stroke-width='1.2'/>"
           "</pattern></defs>"]
    for g in (0, 25, 50, 75, 100):
        out.append(f"<line x1='{left}' x2='{width - right}' y1='{y(g):.1f}' y2='{y(g):.1f}' stroke='#ddd'/>"
                   f"<text x='{left - 4}' y='{y(g) + 3:.1f}' text-anchor='end' fill='#444'>{g}</text>")
    if bars:
        bw = step * 0.5
        for i, b in enumerate(bars):
            if b is None:
                continue
            out.append(f"<rect x='{x(i) - bw / 2:.1f}' y='{y(b):.1f}' width='{bw:.1f}' "
                       f"height='{top + ph - y(b):.1f}' fill='url(#hatch)' stroke='#555'/>")
    for s in series:
        vals = s["values"]
        segs, cur = [], []
        for i, v in enumerate(vals):
            if v is None:
                if cur:
                    segs.append(cur)
                cur = []
            else:
                cur.append((x(i), y(v)))
        if cur:
            segs.append(cur)
        dash = f" stroke-dasharray='{s['dash']}'" if s.get("dash") else ""
        for seg in segs:
            pts = " ".join(f"{a:.1f},{b:.1f}" for a, b in seg)
            out.append(f"<polyline points='{pts}' fill='none' stroke='#111' stroke-width='1.6'{dash}/>")
        for i, v in enumerate(vals):
            if v is None:
                continue
            if s.get("marker") == "square":
                out.append(f"<rect x='{x(i) - 3:.1f}' y='{y(v) - 3:.1f}' width='6' height='6' fill='#fff' stroke='#111'/>")
            else:
                out.append(f"<circle cx='{x(i):.1f}' cy='{y(v):.1f}' r='3' fill='#111'/>")
    main = series[0]["values"] if series else []
    for i, lab in enumerate(labels):
        out.append(f"<text x='{x(i):.1f}' y='{height - bottom + 12}' text-anchor='middle' fill='#333'>"
                   f"{_e(lab[:12])}</text>")
        if i < len(main) and main[i] is None:
            out.append(f"<text x='{x(i):.1f}' y='{y(0) - 4:.1f}' text-anchor='middle' font-style='italic' "
                       f"fill='#555'>AB</text>")
    # legend
    lx = left
    ly = height - 6
    for s in series:
        dash = f" stroke-dasharray='{s['dash']}'" if s.get("dash") else ""
        out.append(f"<line x1='{lx}' x2='{lx + 18}' y1='{ly - 3}' y2='{ly - 3}' stroke='#111' stroke-width='1.6'{dash}/>"
                   f"<text x='{lx + 22}' y='{ly}' fill='#111'>{_e(s['name'])}</text>")
        lx += 40 + 6 * len(s["name"])
    if bars and bar_name:
        out.append(f"<rect x='{lx}' y='{ly - 8}' width='12' height='8' fill='url(#hatch)' stroke='#555'/>"
                   f"<text x='{lx + 16}' y='{ly}' fill='#111'>{_e(bar_name)}</text>")
    out.append("</svg>")
    return "".join(out)


# ── document ────────────────────────────────────────────────────────────────


_CSS = """
*{box-sizing:border-box} body{font-family:Arial,Helvetica,sans-serif;color:#111;font-size:11px;margin:0}
.page{page-break-after:always} .page:last-child{page-break-after:auto}
.head{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:2px solid #111;padding-bottom:4px}
.brand{font-size:17px;font-weight:bold} .title{font-size:13px}
.meta{display:grid;grid-template-columns:repeat(3,1fr);gap:2px 12px;margin:8px 0;font-size:11px}
.mode{display:inline-block;border:1px solid #111;padding:1px 6px;font-weight:bold;font-size:10px}
.block{border:1.5px solid #111;border-radius:6px;padding:8px 10px;margin:8px 0;page-break-inside:avoid}
.block h2{font-size:13px;margin:0 0 6px}
.big{font-size:22px;font-weight:bold} .row{display:flex;gap:22px;align-items:baseline;flex-wrap:wrap}
.lbl{font-size:10px;color:#444;text-transform:uppercase;letter-spacing:.03em}
.suggest{font-size:14px}
table{border-collapse:collapse;width:100%} th,td{border:1px solid #888;padding:3px 5px;text-align:center}
th{background:#eee} td.l{text-align:left} .ab{font-style:italic;color:#555}
.compact th,.compact td{padding:1px 3px;font-size:9px}
.muted{color:#555} .notes{white-space:pre-wrap}
.msg{font-size:10px;color:#333;margin:2px 0}
.subjects{display:grid;grid-template-columns:1fr 1fr;gap:6px}
.subjects h3{font-size:11px;margin:2px 0}
.foot{margin-top:8px;font-size:9px;color:#333;border-top:1px solid #999;padding-top:4px}
.cover{display:flex;flex-direction:column;justify-content:center;min-height:250mm;text-align:center}
.cover h1{font-size:26px;margin:0 0 6px}
"""


def _page(rep: dict, *, brand: str, code: str, generated_at: str) -> str:
    st, std, att = rep["student"], rep.get("standing") or {}, rep["attendance"]
    ins, avm = rep.get("insight") or {}, rep["attendance_vs_marks"]
    parts = [
        "<section class='page'>",
        f"<div class='head'><div><div class='brand'>{_e(brand)}</div><div class='title'>Progress report — "
        f"Parent-Teacher Meeting</div></div><div class='mode'>{_e(rep['mode_label'])}</div></div>",
        "<div class='meta'>",
        f"<div><span class='lbl'>Student</span><br><b>{_e(st['name'])}</b>{' · ' + _e(st['roll']) if st.get('roll') else ''}</div>",
        f"<div><span class='lbl'>Batch</span><br>{_e(rep['batch']['name'])}</div>",
        f"<div><span class='lbl'>Period</span><br>{_d(rep['period']['from'])} – {_d(rep['period']['to'])}</div>",
        "</div>",
    ]
    for m in rep.get("messages", []):
        parts.append(f"<p class='msg'>• {_e(m)}</p>")

    # 1. Where your child stands
    parts.append("<div class='block'><h2>1. Where your child stands</h2><div class='row'>")
    if std and std.get("rank"):
        parts.append(f"<div><div class='lbl'>Rank in batch</div><div class='big'>{std['rank']} <span style='font-size:12px'>of {std['of']}</span></div></div>")
    elif std:
        parts.append("<div><div class='lbl'>Rank in batch</div><div class='big' style='font-size:14px'>Not ranked this period</div></div>")
    label = "Average %" if rep["mode"] == "B" else "Overall %"
    parts.append(f"<div><div class='lbl'>{label}</div><div class='big'>{_pct(std.get('pct'))}</div></div>")
    parts.append(f"<div><div class='lbl'>Batch average</div><div class='big'>{_pct(std.get('batch_avg_pct'))}</div></div>")
    parts.append(f"<div><div class='lbl'>Tests attended</div><div class='big'>{att['tests_attended']}/{att['tests_conducted']}</div></div>")
    if ins.get("status"):
        parts.append(f"<div><div class='lbl'>Progress</div><div class='big' style='font-size:16px'>{_e(ins['status'])}</div></div>")
    parts.append("</div>")
    top3 = std.get("top3") or []
    if top3:
        parts.append("<p class='muted' style='margin:6px 0 0'>Top of the batch: "
                     + " · ".join(f"Rank {t['rank']}: {_pct(t['pct'])}" for t in top3) + "</p>")
    parts.append("</div>")

    # 2. How attendance connects to marks
    parts.append("<div class='block'><h2>2. How attendance connects to marks</h2><div class='row'>")
    k = att.get("class")
    if k:
        parts.append(f"<div><div class='lbl'>Class attendance</div><div class='big'>{_pct(k['pct'])}</div>"
                     f"<div class='muted'>{k['present']} present · {k['absent']} absent days</div></div>")
    parts.append(f"<div><div class='lbl'>Test attendance</div><div class='big'>{_pct(att.get('test_attendance_pct'))}</div></div>")
    parts.append("</div>")
    pts = avm.get("points", [])
    if any(p.get("pct") is not None for p in pts):
        parts.append(svg_lines(
            [p["name"] for p in pts],
            [{"name": "Marks %", "values": [p.get("pct") for p in pts], "marker": "circle"}],
            bars=[p.get("week_class_attendance_pct") for p in pts] if k else None,
            bar_name="Class attendance that week" if k else None,
        ))
    if avm.get("sentence"):
        parts.append(f"<p style='font-size:12px;margin:4px 0 0'><b>{_e(avm['sentence'])}</b></p>")
    if att.get("missed"):
        parts.append("<p class='muted' style='margin:4px 0 0'>Missed tests: "
                     + ", ".join(f"{_e(m['name'])} ({_d(m['date'])})" for m in att["missed"]) + "</p>")
    parts.append("</div>")

    # 3. What we suggest next
    if ins.get("suggestion"):
        parts.append(f"<div class='block'><h2>3. What we suggest next</h2><p class='suggest'>{_e(ins['suggestion'])}</p></div>")

    # test-wise table
    tests = rep.get("tests", [])
    if tests:
        cls = " class='compact'" if rep.get("compact") else ""
        parts.append(f"<h3 style='font-size:12px;margin:10px 0 4px'>Test-wise marks</h3><table{cls}><thead><tr>"
                     "<th>Test</th><th>Date</th><th>Marks</th><th>%</th><th>Batch avg</th><th>Rank</th></tr></thead><tbody>")
        for t in tests:
            if t["attended"]:
                parts.append(f"<tr><td class='l'>{_e(t['name'])}</td><td>{_d(t['date'])}</td>"
                             f"<td>{_n(t['marks'])}/{_n(t['max_marks'])}</td><td>{_pct(t['pct'])}</td>"
                             f"<td>{_pct(t['batch_avg_pct'])}</td><td>{_n(t['rank'])}/{_n(t['of'])}</td></tr>")
            else:
                parts.append(f"<tr><td class='l'>{_e(t['name'])}</td><td>{_d(t['date'])}</td>"
                             f"<td class='ab'>AB</td><td class='ab'>AB</td><td>{_pct(t['batch_avg_pct'])}</td><td>—</td></tr>")
        parts.append("</tbody></table>")

    subjects = [s for s in rep.get("subjects", []) if any(p.get("pct") is not None for p in s["points"])]
    if subjects:
        parts.append("<h3 style='font-size:12px;margin:10px 0 4px'>Subject-wise vs batch average</h3><div class='subjects'>")
        for s in subjects:
            parts.append(f"<div><h3>{_e(s['subject'])} — {_pct(s['avg_pct'])} (batch {_pct(s['batch_avg_pct'])})</h3>")
            parts.append(svg_lines(
                [p["name"] for p in s["points"]],
                [{"name": "Student", "values": [p.get("pct") for p in s["points"]], "marker": "circle"},
                 {"name": "Batch avg", "values": [p.get("batch_avg_pct") for p in s["points"]],
                  "dash": "5,3", "marker": "square"}],
                width=330, height=150,
            ))
            parts.append("</div>")
        parts.append("</div>")

    if rep.get("notes"):
        parts.append(f"<div class='block'><h2>Teacher's notes</h2><p class='notes'>{_e(rep['notes'])}</p></div>")

    parts.append(
        f"<div class='foot'>Report {_e(code)} · Data as of {_e(_ts(rep.get('data_as_of') or generated_at))} · "
        f"Generated by {_e(rep.get('generated_by', '—'))} · {_e(rep['mode_label'])} · {_e(rep.get('mode_note', ''))}</div>"
    )
    parts.append("</section>")
    return "".join(parts)


def _ts(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d %b %Y %H:%M UTC")
    except ValueError:
        return iso


def html_doc(reports: list[tuple[dict, str, str]], *, brand: str, cover: dict | None = None) -> str:
    """``reports`` = [(parent_view, report_code, generated_at_iso)]."""
    pages = []
    if cover:
        pages.append(
            f"<section class='page cover'><h1>{_e(brand)}</h1><p style='font-size:16px'>Parent-Teacher Meeting reports</p>"
            f"<p style='font-size:14px'>{_e(cover.get('batch', ''))}</p>"
            f"<p>{_d(cover.get('from'))} – {_d(cover.get('to'))} · {len(reports)} students</p>"
            f"<p class='mode'>{_e(cover.get('mode_label', ''))}</p></section>"
        )
    pages += [_page(r, brand=brand, code=c, generated_at=g) for r, c, g in reports]
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{_CSS}</style></head><body>{''.join(pages)}</body></html>"


FOOTER = ("<div style='width:100%;font-size:8px;font-family:Arial;color:#444;text-align:center'>"
          "Page <span class='pageNumber'></span> of <span class='totalPages'></span></div>")


async def pdf(reports: list[tuple[dict, str, str]], *, brand: str, cover: dict | None = None) -> bytes:
    return await render_html_to_pdf(html_doc(reports, brand=brand, cover=cover), footer_html=FOOTER)
