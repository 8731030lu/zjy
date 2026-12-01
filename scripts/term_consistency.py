#!/usr/bin/env python3
"""Terminology consistency verifier for bilingual literature translation.

Standard library only. Verifies a locked glossary against a segmented
bilingual translation and reports every conflict deterministically:

  * glossary hygiene: empty glossary, invalid entries, duplicate entries;
  * one source term = one locked translation: entries whose normalized source
    form is identical (case/space/hyphen variants, e.g. "quantum dot" vs
    "quantum-dot") or whose stem matches (singular/plural) must NOT carry
    different translations;
  * per segment: every locked term that occurs in a segment `source` MUST
    occur in that segment's `translation` (locked names are mandatory);
  * reverse-check notes: locked translations appearing in translations whose
    source does not contain the term, terms never used, shared translations.

glossary.json : [{"term": "...", "translation": "...", "first_page": 1}, ...]
segments.json : [{"seg_id": "S1", "source": "...", "translation": "...",
                  "page": 1}, ...]

Hard conflicts (exit 2): glossary_empty, glossary_entry_invalid,
same_source_different_translations, same_stem_different_translations,
locked_translation_missing, segment_entry_invalid, segments_empty.
Notes (exit unaffected): duplicate_entry, term_absent_from_source,
locked_translation_without_source_term, shared_translation,
segment_empty_translation.

Exit codes: 0 = no conflicts, 1 = usage/IO error, 2 = conflicts found.

Usage:
  python term_consistency.py --glossary GLOSSARY.json [-o REPORT.json]
  python term_consistency.py --glossary GLOSSARY.json --segments SEGMENTS.json \
                            [-o REPORT.json]
  python term_consistency.py --self-test
"""
import argparse
import json
import re
import sys

CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def load_text(path):
    with open(path, encoding="utf-8-sig") as f:
        return f.read()


def save_json(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def clean(s):
    return CONTROL_RE.sub(" ", str(s or ""))


def norm_key(s):
    """Casefold, drop hyphens/dashes/apostrophes, drop all whitespace."""
    s = clean(s).lower()
    s = (s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
         .replace("\u2010", "-").replace("\u2011", "-")
         .replace("\u2019", "").replace("'", ""))
    s = s.replace("-", "")
    return re.sub(r"\s+", "", s)


def same_stem(a, b):
    """Same source term ignoring case/space/hyphen and simple s/es plurals."""
    a, b = norm_key(a), norm_key(b)
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) > len(b):
        a, b = b, a
    return len(a) >= 3 and (b == a + "s" or b == a + "es")


def term_regex(term):
    # word-boundary match, case-insensitive; an optional plural -s is allowed
    # so the locked singular term also matches its plural occurrence in text
    body = re.escape(term)
    if term and term[-1].isalpha() and not term.endswith("s"):
        body = body + r"s?"
    return re.compile(r"(?<![A-Za-z0-9])" + body + r"(?![A-Za-z0-9])",
                      re.IGNORECASE)


def term_present(term, text):
    return term_regex(term).search(text) is not None


def check(glossary_path, segments_path=None, out_path=None):
    conflicts, notes = [], []

    try:
        glossary = json.loads(load_text(glossary_path))
    except Exception as e:
        return _fail("glossary_unreadable: %s" % e)
    if not isinstance(glossary, list):
        return _fail("glossary must be a JSON list of "
                     "{term, translation, first_page} objects")

    if not glossary:
        conflicts.append({"type": "glossary_empty",
                          "detail": "no locked terms; build a glossary first"})

    terms = []  # (index, term, translation, first_page)
    for i, entry in enumerate(glossary):
        if not isinstance(entry, dict):
            conflicts.append({"type": "glossary_entry_invalid", "index": i,
                              "detail": "entry is not an object"})
            continue
        term = entry.get("term")
        translation = entry.get("translation")
        first_page = entry.get("first_page")
        if (not isinstance(term, str) or not term.strip() or
                not isinstance(translation, str) or not translation.strip() or
                not (isinstance(first_page, int) or
                     (isinstance(first_page, str) and
                      re.fullmatch(r"\d+", first_page.strip())))):
            conflicts.append({"type": "glossary_entry_invalid", "index": i,
                              "detail": ("needs non-empty string 'term' and "
                                         "'translation' and integer-like "
                                         "'first_page'")})
            continue
        terms.append((i, term.strip(), translation.strip(), first_page))

    seen = {}
    for i, term, translation, fp in terms:
        if (term, translation) in seen:
            notes.append({"type": "duplicate_entry", "index": i,
                          "first_index": seen[(term, translation)],
                          "term": term})
        else:
            seen[(term, translation)] = i

    # one source form -> one locked translation (identical normalized form)
    by_key = {}
    for i, term, translation, fp in terms:
        by_key.setdefault(norm_key(term), []).append((i, term, translation))
    for key, group in sorted(by_key.items()):
        transes = sorted({t for _, _, t in group})
        if len(transes) > 1:
            conflicts.append({
                "type": "same_source_different_translations",
                "source_key": key,
                "variants": [t for _, t, _ in group],
                "translations": transes,
                "detail": "identical source form carries multiple locked names"})

    # one stem -> one locked translation (singular/plural, hyphen variants)
    for a in range(len(terms)):
        for b in range(a + 1, len(terms)):
            ia, ta, tra, _ = terms[a]
            ib, tb, trb, _ = terms[b]
            if same_stem(ta, tb) and tra != trb and norm_key(ta) != norm_key(tb):
                conflicts.append({
                    "type": "same_stem_different_translations",
                    "term_a": ta, "term_b": tb,
                    "translation_a": tra, "translation_b": trb,
                    "detail": "stem-related source terms use different locked names"})

    # shared translations across different source terms (review note)
    by_trans = {}
    for i, term, translation, fp in terms:
        by_trans.setdefault(translation, set()).add(norm_key(term))
    for translation, keys in sorted(by_trans.items()):
        if len(keys) > 1:
            notes.append({"type": "shared_translation",
                          "translation": translation,
                          "source_keys": sorted(keys),
                          "detail": "several source terms share one locked name; "
                                    "confirm this is intentional"})

    if segments_path is not None:
        try:
            segments = json.loads(load_text(segments_path))
        except Exception as e:
            return _fail("segments_unreadable: %s" % e)
        if not isinstance(segments, list):
            return _fail("segments must be a JSON list of "
                         "{seg_id, source, translation, page} objects")
        if not segments:
            conflicts.append({"type": "segments_empty",
                              "detail": "segments.json has no segments"})

        segs = []
        for i, seg in enumerate(segments):
            if not isinstance(seg, dict):
                conflicts.append({"type": "segment_entry_invalid", "index": i,
                                  "detail": "entry is not an object"})
                continue
            missing = [k for k in ("seg_id", "source", "translation", "page")
                       if k not in seg]
            if missing:
                conflicts.append({"type": "segment_entry_invalid", "index": i,
                                  "seg_id": seg.get("seg_id"),
                                  "detail": "missing fields: %s" %
                                            ", ".join(missing)})
                continue
            segs.append({"seg_id": seg.get("seg_id"),
                         "source": clean(seg.get("source")),
                         "translation": clean(seg.get("translation")),
                         "page": seg.get("page")})

        for seg in segs:
            if seg["source"].strip() and not seg["translation"].strip():
                notes.append({"type": "segment_empty_translation",
                              "seg_id": seg["seg_id"],
                              "detail": "non-empty source, empty translation "
                                        "(align_check reports this as an "
                                        "anomaly)"})

        # per-segment locked-name enforcement
        for i, term, translation, fp in terms:
            used_in_source = [s["seg_id"] for s in segs
                              if term_present(term, s["source"])]
            used_in_trans = [s["seg_id"] for s in segs
                             if s["translation"].lower().find(
                                 translation.lower()) >= 0]
            if not used_in_source:
                notes.append({"type": "term_absent_from_source",
                              "term": term, "translation": translation,
                              "detail": "term never occurs in any segment "
                                        "source; dead glossary entry?"})
                continue
            for seg in segs:
                if (seg["seg_id"] in used_in_source and
                        seg["translation"].strip() and
                        seg["seg_id"] not in used_in_trans):
                    conflicts.append({
                        "type": "locked_translation_missing",
                        "term": term, "locked": translation,
                        "seg_id": seg["seg_id"], "page": seg["page"],
                        "detail": "source contains the term but the segment "
                                  "translation lacks the locked name"})
            for seg in segs:
                if (seg["seg_id"] in used_in_trans and
                        seg["seg_id"] not in used_in_source):
                    notes.append({
                        "type": "locked_translation_without_source_term",
                        "term": term, "locked": translation,
                        "seg_id": seg["seg_id"], "page": seg["page"],
                        "detail": "locked name appears where the source term "
                                  "does not; verify"})

    ok = not conflicts
    report = {
        "kind": "term_consistency_report",
        "ok": ok,
        "summary": {
            "n_glossary_entries": len(terms),
            "n_segments": len(segs) if segments_path is not None else None,
            "n_conflicts": len(conflicts),
            "n_notes": len(notes),
        },
        "conflicts": conflicts,
        "notes": notes,
    }
    if out_path:
        save_json(report, out_path)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def _fail(detail):
    rep = {"kind": "term_consistency_report", "ok": False, "error": detail}
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return rep


def selftest():
    import io
    import os
    import tempfile
    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        g_ok = os.path.join(tmp, "glossary_ok.json")
        g_bad = os.path.join(tmp, "glossary_bad.json")
        s_ok = os.path.join(tmp, "segments_ok.json")
        s_bad = os.path.join(tmp, "segments_bad.json")
        json.dump([
            {"term": "quantum dot", "translation": "量子点", "first_page": 1},
            {"term": "quantum dots", "translation": "量子点", "first_page": 2},
            {"term": "annealing", "translation": "退火", "first_page": 1},
        ], open(g_ok, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump([
            {"term": "quantum dot", "translation": "量子点", "first_page": 1},
            {"term": "quantum-dot", "translation": "量子微粒", "first_page": 3},
            {"term": "annealing", "translation": "退火", "first_page": 1},
        ], open(g_bad, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump([
            {"seg_id": "S1", "page": 1,
             "source": "Quantum dot films were annealed at 300 °C.",
             "translation": "量子点薄膜在 300 °C 下退火。"},
        ], open(s_ok, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump([
            {"seg_id": "S1", "page": 1,
             "source": "The quantum dot size was 5 nm.",
             "translation": "该纳米微粒的尺寸为 5 nm。"},
        ], open(s_bad, "w", encoding="utf-8"), ensure_ascii=False)

        old = sys.stdout
        sys.stdout = io.StringIO()
        r_good = check(g_ok, s_ok)
        sys.stdout = old
        ok &= r_good["ok"] is True and r_good["summary"]["n_conflicts"] == 0

        old = sys.stdout
        sys.stdout = io.StringIO()
        r_bad = check(g_bad, s_bad)
        sys.stdout = old
        types = {c["type"] for c in r_bad["conflicts"]}
        ok &= r_bad["ok"] is False
        ok &= "same_source_different_translations" in types
        ok &= "locked_translation_missing" in types
        print("self-test:", "PASS" if ok else "FAIL",
              {"clean_conflicts": r_good["summary"]["n_conflicts"],
               "corrupt_conflict_types": sorted(types)})
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(
        description="terminology consistency verifier for bilingual translation")
    ap.add_argument("--glossary",
                    help="glossary.json: list of {term, translation, first_page}")
    ap.add_argument("--segments",
                    help="segments.json: list of {seg_id, source, translation, "
                         "page} (optional; glossary-only check when omitted)")
    ap.add_argument("-o", "--output", help="write report JSON to this path")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        sys.exit(selftest())
    if not args.glossary:
        ap.error("--glossary is required (or use --self-test)")
    try:
        rep = check(args.glossary, args.segments, args.output)
    except OSError as e:
        print(json.dumps({"kind": "term_consistency_report", "ok": False,
                          "error": "IO error: %s" % e}, ensure_ascii=False))
        sys.exit(1)
    return 0 if rep["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
