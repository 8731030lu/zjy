#!/usr/bin/env python3
"""Verify evidence anchors in slides.json against extracted page text.

For each bullet's anchor (format like `p.3¶2 · Fig.1 · "42.7 kJ/mol"`):
  - parse the page number, paragraph, figure/table/equation, and quoted string;
  - check the page exists in the extracted text (paper_text.json);
  - if a quoted short string is present, check it actually appears on that page
    (normalized, whitespace-tolerant).

Also reports element coverage (research_question / data / methods / findings /
conclusion / limitations) and a light section-heading estimate.

This is a *report* tool: it flags anchors for the agent to fix, but never
invents or rewrites content.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata

PAGE_RE = re.compile(r"p\.\s*(\d+)", re.IGNORECASE)
PARA_RE = re.compile(r"¶\s*(\d+)")
FIG_RE = re.compile(r"(?:Fig|Figure)\.?\s*(\d+)", re.IGNORECASE)
TABLE_RE = re.compile(r"Table\.?\s*(\d+)", re.IGNORECASE)
EQ_RE = re.compile(r"Eq\.?\(?\s*(\d+)", re.IGNORECASE)
# ASCII double quotes, curly double quotes, and CJK corner brackets
QUOTE_RE = re.compile(r'"([^"]+)"|“([^”]+)”|「([^」]+)」')


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    s = re.sub(r"\s+", " ", s).strip().lower()
    for ch in ("−", "–", "—", "‐", "‑"):
        s = s.replace(ch, "-")
    return s


def parse_anchor(anchor: str) -> dict:
    if not anchor:
        return {}
    out: dict = {}
    m = PAGE_RE.search(anchor)
    out["page"] = int(m.group(1)) if m else None
    m = PARA_RE.search(anchor)
    out["para"] = int(m.group(1)) if m else None
    m = FIG_RE.search(anchor)
    out["fig"] = m.group(1) if m else None
    m = TABLE_RE.search(anchor)
    out["table"] = m.group(1) if m else None
    m = EQ_RE.search(anchor)
    out["eq"] = m.group(1) if m else None
    out["quote"] = None
    for m in QUOTE_RE.finditer(anchor):
        for g in m.groups():
            if g:
                out["quote"] = g
                break
        if out["quote"]:
            break
    return out


def _quote_found(quote: str, page_text: str) -> bool:
    nq = norm(quote)
    nt = norm(page_text)
    if not nq:
        return False
    if nq in nt:
        return True
    # whitespace-tolerant fallback: PDF line breaks often split words
    return nq.replace(" ", "") in nt.replace(" ", "")


def verify_anchors(slides: dict, text_data: dict | None) -> dict:
    pages = {}
    if text_data:
        for p in text_data.get("pages") or []:
            pages[p.get("page")] = p.get("text") or ""
    total_pages = (text_data or {}).get("total_pages") or len(pages)

    stats = {"total": 0, "page_confirmed": 0, "page_missing": 0,
             "quote_confirmed": 0, "quote_mismatch": 0, "no_quote": 0,
             "no_anchor": 0}
    rows = []
    for it in slides.get("slides") or []:
        section = it.get("section") or "?"
        for b in (it.get("bullets") or []):
            anchor = b.get("anchor")
            stats["total"] += 1
            text = (b.get("text") or "")[:100]
            if not anchor:
                stats["no_anchor"] += 1
                rows.append({"section": section, "text": text, "anchor": None,
                             "page": None, "status": "no_anchor"})
                continue
            p = parse_anchor(anchor)
            page = p.get("page")
            quote = p.get("quote")

            if page is None:
                stats["page_missing"] += 1
                status = "page_missing"
            elif (total_pages and not (1 <= page <= total_pages)) or (page not in pages):
                stats["page_missing"] += 1
                status = "page_missing"
            else:
                stats["page_confirmed"] += 1
                status = "page_confirmed"

            if quote:
                if _quote_found(quote, pages.get(page, "")):
                    stats["quote_confirmed"] += 1
                    status = "quote_confirmed"
                else:
                    stats["quote_mismatch"] += 1
                    if status == "page_confirmed":
                        status = "quote_mismatch"
            else:
                stats["no_quote"] += 1

            rows.append({"section": section, "text": text, "anchor": anchor,
                         "page": page, "status": status})
    return {"stats": stats, "rows": rows}


def section_coverage(slides: dict, text_data: dict | None) -> dict:
    summary = slides.get("summary") or {}
    items = slides.get("slides") or []
    sec_lower = [(it.get("section") or "").lower() for it in items]
    joined = " | ".join(sec_lower)

    def has(*needles: str) -> bool:
        return any(n in joined for n in needles)

    elements = {
        "research_question": bool(summary.get("research_question")),
        "data": bool(summary.get("data")),
        "methods": bool(summary.get("methods")) or has("methods", "method", "方法", "实验", "experiment"),
        "findings": bool(summary.get("key_finding")) or has("results", "result", "结果", "discussion", "讨论"),
        "conclusion": bool(summary.get("conclusion")) or has("conclusion", "结论"),
        "limitations": bool(slides.get("limitations")) or bool(summary.get("limitations")),
    }
    missing = [k for k, v in elements.items() if not v]

    headings = []
    if text_data:
        for p in (text_data.get("pages") or []):
            for line in (p.get("text") or "").splitlines():
                s = line.strip()
                if 2 < len(s) < 60 and re.match(r"^\d+(\.\d+)*\s+\S", s):
                    headings.append(s)
    return {
        "elements": elements,
        "missing_elements": missing,
        "detected_numbered_headings": len(headings),
        "slide_sections": [it.get("section") for it in items],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify anchors and coverage.")
    ap.add_argument("--slides", required=True, help="path to slides.json")
    ap.add_argument("--text", default=None, help="path to paper_text.json from extract_pdf.py")
    ap.add_argument("--out", required=True, help="path to write verification report JSON")
    args = ap.parse_args()

    with open(args.slides, encoding="utf-8") as f:
        slides = json.load(f)
    text_data = None
    if args.text and os.path.exists(args.text):
        with open(args.text, encoding="utf-8") as f:
            text_data = json.load(f)

    report = {
        "case_id": slides.get("case_id"),
        "anchor_verification": verify_anchors(slides, text_data),
        "section_coverage": section_coverage(slides, text_data),
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    try:
        print(json.dumps(report, ensure_ascii=False))
    except UnicodeEncodeError:
        print(json.dumps(report, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
