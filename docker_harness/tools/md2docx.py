#!/usr/bin/env python3
"""Minimal Markdown -> .docx for the IFARLAB reports (pandoc is not installed here).
Handles: # headings, paragraphs, - / 1. lists (one level + one nested), | tables |,
``` code blocks ```, **bold**, `code`, [text](link) (text kept). Usage: md2docx.py IN.md OUT.docx"""
import re
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Pt, Cm

INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")


def add_inline(par, text):
    text = text.replace("<br>", "\n")
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            par.add_run(part[2:-2]).bold = True
        elif part.startswith("`") and part.endswith("`"):
            r = par.add_run(part[1:-1])
            r.font.name = "Consolas"
            r.font.size = Pt(9)
        elif part.startswith("["):
            par.add_run(re.match(r"\[([^\]]+)\]", part).group(1))
        else:
            par.add_run(part)


def table(doc, rows):
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    cells = [r for r in cells if not all(re.fullmatch(r":?-{2,}:?", c) for c in r)]
    n = max(len(r) for r in cells)
    t = doc.add_table(rows=len(cells), cols=n)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.LEFT
    for i, r in enumerate(cells):
        for j in range(n):
            c = t.cell(i, j)
            c.text = ""
            p = c.paragraphs[0]
            add_inline(p, r[j] if j < len(r) else "")
            for run in p.runs:
                run.font.size = Pt(8.5)
                if i == 0:
                    run.bold = True
    doc.add_paragraph()


def convert(src, dst):
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10.5)
    for s in doc.sections:
        s.left_margin = s.right_margin = Cm(2)
    lines = open(src, encoding="utf-8").read().split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```"):
            j = i + 1
            buf = []
            while j < len(lines) and not lines[j].startswith("```"):
                buf.append(lines[j])
                j += 1
            p = doc.add_paragraph()
            r = p.add_run("\n".join(buf))
            r.font.name = "Consolas"
            r.font.size = Pt(8.5)
            i = j + 1
            continue
        if ln.startswith("|"):
            j = i
            rows = []
            while j < len(lines) and lines[j].startswith("|"):
                rows.append(lines[j])
                j += 1
            table(doc, rows)
            i = j
            continue
        m = re.match(r"^(#{1,4}) (.*)", ln)
        if m:
            doc.add_heading(m.group(2), level=min(len(m.group(1)), 4) if len(m.group(1)) > 1 else 0)
        elif re.match(r"^\s*[-*] ", ln):
            lvl = 2 if ln.startswith("  ") else 1
            p = doc.add_paragraph(style="List Bullet" if lvl == 1 else "List Bullet 2")
            add_inline(p, re.sub(r"^\s*[-*] ", "", ln))
        elif re.match(r"^\s*\d+\. ", ln):
            p = doc.add_paragraph(style="List Number" if not ln.startswith("  ") else "List Number 2")
            add_inline(p, re.sub(r"^\s*\d+\. ", "", ln))
        elif ln.strip():
            p = doc.add_paragraph()
            add_inline(p, ln.strip())
        i += 1
    doc.save(dst)


if __name__ == "__main__":
    convert(sys.argv[1], sys.argv[2])
