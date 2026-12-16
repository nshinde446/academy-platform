"""Build the user guide from docs/user-guide/content.py into
frontend/public/documentation/ (served in the app at /documentation, behind login):

  index.html                         web guide (screenshots in img/)
  Academy-Platform-User-Guide.docx   Word copy, images embedded
  Academy-Platform-User-Guide.pdf    exported from the .docx with Word (not by this script)

    python scripts/kt/build_guide.py
"""

from __future__ import annotations

import html
import importlib.util
import io
import re
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "docs" / "user-guide"
ROOT = REPO / "frontend" / "public" / "documentation"
spec = importlib.util.spec_from_file_location("content", SRC / "content.py")
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)

# Role keys used by the web guide's "Show what I can use" filter.
ROLE_KEYS = [("SA", "Super Admin"), ("BA", "Branch Admin"), ("AH", "Academic Head"),
             ("T", "Teacher (admin login)"), ("FC", "Floor Coordinator"), ("AC", "Accounts"),
             ("PA", "Payroll Admin"), ("ST", "Staff — teaching"), ("SN", "Staff — non-teaching")]


def role_keys(text: str, prev: set[str]) -> set[str]:
    t = text.lower()
    if t.startswith("as above"):
        return set(prev)
    if t == "everyone":
        return {k for k, _ in ROLE_KEYS}
    out = set()
    pairs = [("super admin", "SA"), ("branch admin", "BA"), ("academic head", "AH"),
             ("floor coordinator", "FC"), ("accounts", "AC"), ("payroll admin", "PA")]
    for needle, k in pairs:
        if needle in t:
            out.add(k)
    if re.search(r"(^|, )teacher($|,| )", t):
        out.add("T")
    if "all staff" in t:
        out |= {"ST", "SN"}
    if "non-teaching staff" in t:
        out.add("SN")
    elif "teaching staff" in t:
        out.add("ST")
    return out


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def inline(s: str) -> str:
    """Escape, then bold quoted UI labels like 'Keep' lightly (no markup in content)."""
    return esc(s)


# ── HTML ─────────────────────────────────────────────────────────────────────

CSS = """
:root{
  /* Layout: fixed contents rail on the left, reading column (max 880px) on the right. */
  --bg:#f6f7f9; --panel:#ffffff; --fg:#17202b; --muted:#5b6675; --line:#dde2e8;
  --accent:#0f3d6e; --accent-soft:#e6eef7; --tip:#fff6e0; --tip-line:#e8c66a; --chip:#eef1f5;
  --f-display:"Space Grotesk",system-ui,sans-serif; --f-body:"Source Sans 3",system-ui,sans-serif;
  --f-mono:"JetBrains Mono",ui-monospace,monospace;
}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){
  --bg:#0f141a; --panel:#161d25; --fg:#e6ebf1; --muted:#9aa6b4; --line:#2a3440;
  --accent:#8fb8e6; --accent-soft:#1c2a3a; --tip:#2b2614; --tip-line:#8a7432; --chip:#202a35; color-scheme:dark}}
:root[data-theme="dark"]{
  --bg:#0f141a; --panel:#161d25; --fg:#e6ebf1; --muted:#9aa6b4; --line:#2a3440;
  --accent:#8fb8e6; --accent-soft:#1c2a3a; --tip:#2b2614; --tip-line:#8a7432; --chip:#202a35; color-scheme:dark}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{background:var(--bg);color:var(--fg);font:16px/1.6 var(--f-body);margin:0}
a{color:var(--accent)}
.wrap{display:grid;grid-template-columns:290px minmax(0,1fr);min-height:100vh}
nav.toc{min-width:0;position:sticky;top:0;height:100vh;overflow:auto;border-right:1px solid var(--line);
  background:var(--panel);padding:20px 16px 40px}
.brand{font:600 17px/1.25 var(--f-display);margin:0 0 4px}
.brand small{display:block;font:500 12px var(--f-body);color:var(--muted);letter-spacing:.02em}
.filters{margin:16px 0 12px;display:grid;gap:8px}
.filters label{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.filters input,.filters select{width:100%;padding:8px 10px;border:1px solid var(--line);border-radius:6px;
  background:var(--bg);color:var(--fg);font:inherit;font-size:14px}
nav.toc ol{list-style:none;margin:0;padding:0}
nav.toc li.ch{margin-top:14px}
nav.toc li.ch>a{font:600 13px var(--f-display);color:var(--fg);text-decoration:none}
nav.toc li.sec a{display:block;padding:3px 0 3px 10px;font-size:14px;color:var(--muted);text-decoration:none;
  border-left:2px solid transparent}
nav.toc li.sec a:hover,nav.toc li.sec a:focus-visible{color:var(--fg);border-left-color:var(--accent)}
main{min-width:0;padding-block:40px 80px;padding-left:max(16px,env(safe-area-inset-left,0px));
  padding-right:max(16px,env(safe-area-inset-right,0px))}
.col{max-width:880px;margin:0 auto}
header.cover h1{font:700 clamp(28px,4vw,40px)/1.1 var(--f-display);margin:0 0 10px;text-wrap:balance}
header.cover p{color:var(--muted);margin:0 0 6px;max-width:65ch}
.meta{font:12px var(--f-mono);color:var(--muted)}
h2.chapter{font:700 26px/1.2 var(--f-display);margin:64px 0 6px;padding-top:12px;border-top:2px solid var(--fg)}
.chapter-intro{color:var(--muted);max-width:65ch;margin:0 0 8px}
section.s{margin:40px 0 0}
section.s h3{font:600 20px/1.3 var(--f-display);margin:0 0 6px;text-wrap:balance}
.who{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 10px}
.who span{font-size:12px;background:var(--chip);border-radius:4px;padding:2px 8px;color:var(--muted)}
.what{margin:0 0 12px;max-width:68ch}
figure{margin:0 0 14px;border:1px solid var(--line);border-radius:8px;overflow:hidden;background:var(--panel)}
figure img{display:block;width:100%;height:auto;cursor:zoom-in}
figcaption{font-size:12px;color:var(--muted);padding:6px 10px;border-top:1px solid var(--line);
  font-family:var(--f-mono)}
ol.steps{margin:0 0 12px;padding-left:22px;max-width:68ch}
ol.steps li{margin:4px 0}
.tips{background:var(--tip);border-left:3px solid var(--tip-line);padding:8px 14px;border-radius:0 6px 6px 0;
  max-width:68ch}
.tips p{margin:4px 0;font-size:15px}
.tips b{font:600 12px var(--f-display);text-transform:uppercase;letter-spacing:.06em}
table{border-collapse:collapse;width:100%;font-size:14px;background:var(--panel)}
.tw{overflow-x:auto;border:1px solid var(--line);border-radius:8px;margin:12px 0}
th,td{border-bottom:1px solid var(--line);padding:7px 10px;text-align:left;vertical-align:top}
th{font:600 12px var(--f-display);color:var(--muted);text-transform:uppercase;letter-spacing:.04em;background:var(--accent-soft)}
td.c{text-align:center;font-family:var(--f-mono)}
.y{color:var(--accent);font-weight:700}
.routine h4{font:600 15px var(--f-display);margin:18px 0 6px}
.routine ul{margin:0;padding-left:20px}
dl.gl dt{font-weight:700;margin-top:10px}
dl.gl dd{margin:2px 0 0;color:var(--fg);max-width:68ch}
.lightbox{position:fixed;inset:0;background:rgba(10,14,20,.88);display:flex;align-items:center;
  justify-content:center;padding:max(16px,env(safe-area-inset-top,0px)) 16px;z-index:20}
.lightbox img{max-width:100%;max-height:100%;border-radius:6px;cursor:zoom-out}
.empty{color:var(--muted);font-style:italic}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (max-width:900px){.wrap{grid-template-columns:1fr} nav.toc{position:static;height:auto;border-right:0;
  border-bottom:1px solid var(--line)} nav.toc .list{max-height:40vh;overflow:auto}}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
html{scroll-behavior:smooth}
"""

JS = """
const sel=document.getElementById('role'), q=document.getElementById('q');
function apply(){
  const r=sel.value, t=q.value.trim().toLowerCase();
  document.querySelectorAll('section.s').forEach(s=>{
    const okR=!r||s.dataset.roles.split(' ').includes(r);
    const okT=!t||s.textContent.toLowerCase().includes(t);
    s.hidden=!(okR&&okT);
    const l=document.querySelector('nav a[href="#'+s.id+'"]'); if(l) l.parentElement.hidden=s.hidden;
  });
  document.querySelectorAll('h2.chapter').forEach(h=>{
    const secs=[...document.querySelectorAll('section.s[data-ch="'+h.id+'"]')];
    const any=secs.some(s=>!s.hidden)||!secs.length; h.hidden=!any;
    const intro=h.nextElementSibling; if(intro&&intro.classList.contains('chapter-intro')) intro.hidden=!any;
  });
  try{localStorage.setItem('kt-role',r)}catch(e){}
}
try{const v=localStorage.getItem('kt-role'); if(v) sel.value=v}catch(e){}
sel.addEventListener('change',apply); q.addEventListener('input',apply); apply();
document.addEventListener('click',e=>{
  const img=e.target.closest('figure img'); const lb=document.querySelector('.lightbox');
  if(img){lb.querySelector('img').src=img.src; lb.querySelector('img').alt=img.alt; lb.hidden=false}
  else if(e.target.closest('.lightbox')) lb.hidden=true;
});
document.addEventListener('keydown',e=>{if(e.key==='Escape')document.querySelector('.lightbox').hidden=true});
"""


def build_html() -> str:
    toc, body = [], []
    role_opts = "".join(f'<option value="{k}">{esc(n)}</option>' for k, n in ROLE_KEYS)
    for ch in C.CHAPTERS:
        prev: set[str] = set()
        secs_toc = []
        for s in ch["sections"]:
            keys = role_keys(s["roles"], prev)
            prev = keys
            secs_toc.append(f'<li class="sec"><a href="#{s["id"]}">{esc(s["title"])}</a></li>')
            who = "".join(f"<span>{esc(x.strip())}</span>" for x in s["roles"].split(","))
            steps = ("<ol class='steps'>" + "".join(f"<li>{inline(x)}</li>" for x in s["steps"])
                     + "</ol>") if s["steps"] else ""
            tips = ("<div class='tips'><b>Tips</b>" + "".join(f"<p>{inline(x)}</p>" for x in s["tips"])
                    + "</div>") if s["tips"] else ""
            body.append(
                f'<section class="s" id="{s["id"]}" data-ch="{ch["id"]}" data-roles="{" ".join(sorted(keys))}">'
                f'<h3>{esc(s["title"])}</h3><div class="who">{who}</div>'
                f'<p class="what">{inline(s["what"])}</p>'
                f'<figure><img loading="lazy" src="img/{s["img"]}" alt="Screenshot: {esc(s["title"])}">'
                f'<figcaption>Screen: {esc(s["title"])} · click to enlarge</figcaption></figure>'
                f"{steps}{tips}</section>")
        toc.append(f'<li class="ch"><a href="#{ch["id"]}">{esc(ch["title"])}</a><ol>{"".join(secs_toc)}</ol></li>')
        body.insert(len(body) - len(ch["sections"]),
                    f'<h2 class="chapter" id="{ch["id"]}">{esc(ch["title"])}</h2>'
                    f'<p class="chapter-intro">{esc(ch["intro"])}</p>')

    roles_rows = "".join(f"<tr><td><b>{esc(n)}</b></td><td>{esc(w)}</td><td>{esc(s)}</td></tr>"
                         for n, w, s in C.ROLES)
    mhead = "".join(f"<th>{esc(c)}</th>" for c in C.MATRIX_COLS)
    mrows = "".join(
        "<tr><td>" + esc(f) + "</td>" + "".join(
            f'<td class="c">{"<span class=y>✓</span>" if v == "Y" else ("granted" if v == "g" else "–")}</td>'
            for v in flags) + "</tr>" for f, flags in C.MATRIX)
    routines = "".join(f"<h4>{esc(t)}</h4><ul>" + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul>"
                       for t, items in C.ROUTINES)
    gloss = "".join(f"<dt>{esc(t)}</dt><dd>{esc(d)}</dd>" for t, d in C.GLOSSARY)
    faq = "".join(f"<dt>{esc(t)}</dt><dd>{esc(d)}</dd>" for t, d in C.FAQ)

    toc_extra = ('<li class="ch"><a href="#roles-overview">Roles and access</a></li>'
                 '<li class="ch"><a href="#routines">Daily checklists</a></li>'
                 '<li class="ch"><a href="#glossary">Glossary</a></li>'
                 '<li class="ch"><a href="#faq">Troubleshooting</a></li>')

    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Academy Platform User Guide</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=Source+Sans+3:wght@400;600;700&family=JetBrains+Mono:wght@400&display=swap">
<style>{CSS}</style>
<div class="wrap">
<nav class="toc" aria-label="Contents">
  <p class="brand">Academy Platform<small>User Guide · KT pack</small></p>
  <div class="filters">
    <label for="role">Show what I can use</label>
    <select id="role"><option value="">All roles</option>{role_opts}</select>
    <label for="q">Search</label>
    <input id="q" type="search" placeholder="e.g. late fine, WOF, rank list">
  </div>
  <div class="list"><ol>{toc_extra}{"".join(toc)}</ol></div>
</nav>
<main><div class="col">
<header class="cover">
  <h1>{esc(C.TITLE)}</h1>
  <p>{esc(C.SUBTITLE)}.</p>
  <p>Pick your role on the left to see only the screens you can use. Every screenshot uses made-up
  demo data; your screens show your own academy's names and numbers.</p>
  <p class="meta">{esc(C.VERSION)} · Download:
  <a href="Academy-Platform-User-Guide.pdf" download>PDF</a> ·
  <a href="Academy-Platform-User-Guide.docx" download>Word</a> ·
  <a href="/home">Back to the app</a></p>
</header>
<h2 class="chapter" id="roles-overview">Roles and access</h2>
<p class="chapter-intro">Who uses the system, what they see first, and which areas each role can open.</p>
<div class="tw"><table><tr><th>Role</th><th>Who</th><th>Sees</th></tr>{roles_rows}</table></div>
<div class="tw"><table><tr><th>Area</th>{mhead}</tr>{mrows}</table></div>
<p class="chapter-intro">{esc(C.MATRIX_NOTE)}</p>
<h2 class="chapter" id="routines">Daily checklists</h2>
<p class="chapter-intro">What each role does day to day; the chapters below show how.</p>
<div class="routine">{routines}</div>
{"".join(body)}
<h2 class="chapter" id="glossary">Glossary</h2>
<dl class="gl">{gloss}</dl>
<h2 class="chapter" id="faq">Troubleshooting</h2>
<dl class="gl">{faq}</dl>
</div></main></div>
<div class="lightbox" hidden><img alt=""></div>
<script>{JS}</script>
"""


# ── Word ─────────────────────────────────────────────────────────────────────

def build_docx(path: Path) -> None:
    from docx import Document
    from docx.enum.text import WD_BREAK
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)  # A4
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Cm(2))
    navy = RGBColor(0x0F, 0x3D, 0x6E)
    st = doc.styles
    st["Normal"].font.name = "Calibri"
    st["Normal"].font.size = Pt(11)
    for name, size in (("Title", 26), ("Heading 1", 18), ("Heading 2", 13.5)):
        st[name].font.name = "Calibri"
        st[name].font.size = Pt(size)
        st[name].font.bold = True
        st[name].font.color.rgb = navy
        st[name].paragraph_format.keep_with_next = True
        st[name].paragraph_format.space_before = Pt(14 if name != "Title" else 0)
        st[name].paragraph_format.space_after = Pt(6)

    doc.add_paragraph(C.TITLE, style="Title")
    p = doc.add_paragraph(C.SUBTITLE + ".")
    p.runs[0].font.size = Pt(13)
    doc.add_paragraph(C.VERSION).runs[0].font.color.rgb = RGBColor(0x5B, 0x66, 0x75)
    doc.add_paragraph("All screenshots use made-up demo data.").runs[0].italic = True

    # Table of contents field (Word fills it on open: right-click → Update field).
    ch = doc.add_paragraph()
    cr = ch.add_run("Contents")
    cr.bold = True
    cr.font.size = Pt(18)
    cr.font.color.rgb = navy
    para = doc.add_paragraph()
    for kind, text in (("begin", None), (None, 'TOC \\o "1-2" \\h \\z \\u'), ("separate", None),
                       (None, "Right-click here and choose Update Field to build the contents."),
                       ("end", None)):
        run = para.add_run()
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
            run._r.append(el)
        elif text.startswith("TOC"):
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
            run._r.append(el)
        else:
            run.text = text
    para.add_run().add_break(WD_BREAK.PAGE)

    def shade(cell, hexcolor):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hexcolor)
        tcPr.append(shd)

    def table(headers, rows, widths=None, size=9.5):
        t = doc.add_table(rows=1, cols=len(headers))
        t.style = "Table Grid"
        for i, h in enumerate(headers):
            c = t.rows[0].cells[i]
            c.text = h
            c.paragraphs[0].runs[0].bold = True
            c.paragraphs[0].runs[0].font.size = Pt(size)
            shade(c, "E6EEF7")
        for r in rows:
            cells = t.add_row().cells
            for i, v in enumerate(r):
                cells[i].text = v
                for run in cells[i].paragraphs[0].runs:
                    run.font.size = Pt(size)
        if widths:
            for row in t.rows:
                for i, w in enumerate(widths):
                    row.cells[i].width = Cm(w)
        return t

    doc.add_heading("Roles and access", level=1)
    table(["Role", "Who", "Sees"], C.ROLES, [3.5, 6.5, 7])
    doc.add_paragraph()
    mark = {"Y": "✓", "g": "granted", "-": "–"}
    table(["Area", *C.MATRIX_COLS], [(f, *[mark[v] for v in flags]) for f, flags in C.MATRIX],
          [4.2] + [1.42] * 9, size=7.5)
    doc.add_paragraph(C.MATRIX_NOTE).runs[0].font.size = Pt(9)

    doc.add_heading("Daily checklists", level=1)
    for title, items in C.ROUTINES:
        doc.add_heading(title, level=2)
        for x in items:
            doc.add_paragraph(x, style="List Bullet")

    for ch in C.CHAPTERS:
        doc.add_page_break()
        doc.add_heading(ch["title"], level=1)
        doc.add_paragraph(ch["intro"])
        for s in ch["sections"]:
            doc.add_heading(s["title"], level=2)
            who = doc.add_paragraph()
            r = who.add_run("Who can use it: ")
            r.bold = True
            r.font.size = Pt(9.5)
            r2 = who.add_run(s["roles"])
            r2.font.size = Pt(9.5)
            who.paragraph_format.keep_with_next = True
            wp = doc.add_paragraph(s["what"])
            wp.paragraph_format.keep_with_next = True
            img = Image.open(ROOT / "img" / s["img"]).convert("RGB")
            if img.height > img.width * 1.6:  # very tall full-page shots: keep the top
                img = img.crop((0, 0, img.width, int(img.width * 1.6)))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=82)
            buf.seek(0)
            doc.add_picture(buf, width=Cm(17))
            doc.paragraphs[-1].paragraph_format.keep_with_next = True
            cap = doc.add_paragraph(f"Screen: {s['title']}")
            cap.runs[0].italic = True
            cap.runs[0].font.size = Pt(8.5)
            # Numbered by hand: Word's List Number would run on across sections.
            for i, x in enumerate(s["steps"], start=1):
                text = x if re.match(r"^\d+\. ", x) else f"{i}. {x}"
                sp = doc.add_paragraph(text)
                sp.paragraph_format.left_indent = Cm(0.6)
                sp.paragraph_format.first_line_indent = Cm(-0.6)
                sp.paragraph_format.space_after = Pt(2)
            for x in s["tips"]:
                tp = doc.add_paragraph()
                tr = tp.add_run("Tip: ")
                tr.bold = True
                tp.add_run(x)

    doc.add_page_break()
    doc.add_heading("Glossary", level=1)
    table(["Term", "Meaning"], C.GLOSSARY, [4, 13])
    doc.add_heading("Troubleshooting", level=1)
    table(["Problem", "What to do"], C.FAQ, [5, 12])
    doc.save(path)


if __name__ == "__main__":
    import sys
    (ROOT / "index.html").write_text(build_html(), encoding="utf-8")
    print("built", ROOT / "index.html")
    if "--html-only" not in sys.argv:  # rebuilding the .docx drops Word's filled-in TOC
        out = ROOT / "Academy-Platform-User-Guide.docx"
        build_docx(out)
        print("built", out, out.stat().st_size // 1024, "KB")
