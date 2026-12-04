"""MATRIX winner certificate (PRD §6.8) — A4 landscape, print-safe."""

from __future__ import annotations

import html
from datetime import date

from app.modules.attendance.services.attendance_export_service import render_html_to_pdf


def _e(v) -> str:
    return html.escape("" if v is None else str(v))


def certificate_html(comp: dict, winner: dict, *, brand: str) -> str:
    month = comp["month"]
    month_txt = (date.fromisoformat(month) if isinstance(month, str) else month).strftime("%B %Y")
    score = (f"{winner['score']:.2f}%" if comp["absent_mode"] == "B" else f"{winner['score']:g} marks")
    members = ", ".join(_e(m["name"]) for m in winner.get("members", []))
    joint = " (joint winners)" if len(comp.get("winners", [])) > 1 else ""
    return f"""<!DOCTYPE html><html><head><meta charset='utf-8'><style>
body{{margin:0;font-family:Georgia,'Times New Roman',serif;color:#111}}
.frame{{border:6px double #111;margin:6mm;height:178mm;display:flex;flex-direction:column;
align-items:center;justify-content:center;text-align:center;padding:10mm}}
.brand{{font-size:20px;letter-spacing:.12em;text-transform:uppercase}}
h1{{font-size:44px;margin:8px 0 2px}} .sub{{font-size:16px;margin:0 0 18px}}
.group{{font-size:38px;font-weight:bold;margin:6px 0}} .emoji{{font-size:40px}}
.members{{font-size:15px;max-width:230mm;margin:10px auto}} .meta{{font-size:13px;color:#333;margin-top:16px}}
</style></head><body><div class='frame'>
<div class='brand'>{_e(brand)}</div>
<h1>Certificate of Victory</h1>
<p class='sub'>MATRIX Competition · {_e(comp['batch_name'])} · {_e(month_txt)}{joint}</p>
<div class='emoji'>{_e(winner.get('emoji') or '🏆')}</div>
<div class='group'>{_e(winner['name'])}</div>
<div class='members'>{members}</div>
<div class='meta'>Final score: {_e(score)} · {_e(comp['mode_label'])}</div>
</div></body></html>"""


async def certificate_pdf(comp: dict, winner: dict, *, brand: str) -> bytes:
    return await render_html_to_pdf(certificate_html(comp, winner, brand=brand), landscape=True)
