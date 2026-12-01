#!/usr/bin/env python3
"""Segment alignment verifier for bilingual literature translation.

Standard library only. Verifies segments.json:

  * seg_id uniqueness and contiguity: one consistent prefix (S/P/none) and a
    consecutive integer sequence 1..n — no gaps, no duplicates, no renumber;
  * 1:1 source/translation pairing: every segment carries a non-empty source
    and a non-empty translation (no dropped, no silently skipped segments);
    whole-segment source text duplicated across segments is reported;
  * page locators: integer >= 1 or "a-b" range with a <= b; the sequence
    (start, end) must be monotonic non-decreasing (no page going backwards);
  * optional --source ORIGINAL.txt: every segment source must occur verbatim
    (control chars stripped, whitespace collapsed) in the original text —
    detects fabricated or silently edited source material.

Advisories (exit unaffected): sentence-count parity per segment and
cross-page continuation candidates (segment ending mid-sentence).

segments.json : [{"seg_id": "S1", "source": "...", "translation": "...",
                  "page": 1}, ...]

Exit codes: 0 = no anomalies, 1 = usage/IO error, 2 = anomalies found.

Usage:
  python align_check.py --segments SEGMENTS.json [-o REPORT.json]
  python align_check.py --segments SEGMENTS.json --source ORIGINAL.txt \
                        [-o REPORT.json]
  python align_check.py --self-test
"""
import argparse
import json
import re
import sys

CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
EN_SENT_END = re.compile(r"[.!?;]+(?=\s+[A-Z\"'(\[]|\s*$)")
ZH_SENT_END = re.compile(r"[。！？；]")


def load_text(path):
    with open(path, encoding="utf-8-sig") as f:
        return f.read()


def save_json(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def clean(s):
    return CONTROL_RE.sub(" ", str(s or "")).replace("\r", " ")


def collapse(s):
    return re.sub(r"\s+", " ", clean(s)).strip()


def seq_key(seg_id):
    """Return (prefix, number) for S3/P12/7; None when not integer-suffixed."""
    m = re.match(r"^([A-Za-z]+)?(\d+)$", str(seg_id).strip())
    if not m:
        return None
    return (m.group(1) or ""), int(m.group(2))


def parse_page(p):
    if isinstance(p, bool):
        return None
    if isinstance(p, int):
        return (p, p) if p >= 1 else None
    s = str(p).strip()
    m = re.fullmatch(r"(\d+)\s*(?:[-–—~]|to)\s*(\d+)", s, re.IGNORECASE)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return (a, b) if 1 <= a <= b else None
    m = re.fullmatch(r"(\d+)", s)
    if m:
        return (int(m.group(1)), int(m.group(1))) if int(m.group(1)) >= 1 else None
    return None


def en_sentence_count(text):
    return len(EN_SENT_END.findall(text)) or (1 if text.strip() else 0)


def zh_sentence_count(text):
    n = len(ZH_SENT_END.findall(text))
    if n == 0 and text.strip():
        n = max(1, len(re.findall(r"[,，:：]\s*", text)) // 2)
    return n


def check(segments_path, source_path=None, out_path=None):
    try:
        segments = json.loads(load_text(segments_path))
    except OSError:
        raise
    except Exception as e:
        return _fail("segments_unreadable: %s" % e)
    if not isinstance(segments, list):
        return _fail("segments must be a JSON list of "
                     "{seg_id, source, translation, page} objects")

    full_source = None
    if source_path:
        try:
            full_source = collapse(load_text(source_path))
        except OSError:
            raise

    anomalies, advisories = [], []
    parsed = []  # (index, seg_id, seq, page_pair, source_collapsed, translation)
    seen_ids = {}

    for i, seg in enumerate(segments):
        if not isinstance(seg, dict):
            anomalies.append({"type": "segment_not_object", "index": i,
                              "detail": "entry is not an object"})
            continue
        seg_id = seg.get("seg_id")
        for field in ("seg_id", "source", "translation", "page"):
            if field not in seg:
                anomalies.append({"type": "segment_missing_field",
                                  "seg_id": seg_id, "field": field,
                                  "detail": "missing required field"})
        source = clean(seg.get("source", ""))
        translation = clean(seg.get("translation", ""))
        page_pair = parse_page(seg.get("page"))
        if page_pair is None:
            anomalies.append({"type": "page_invalid", "seg_id": seg_id,
                              "page": seg.get("page"),
                              "detail": "page must be int >= 1 or 'a-b' "
                                        "range with 1 <= a <= b"})
            page_pair = (0, 0)
        key = seq_key(seg_id)
        if key is None:
            anomalies.append({"type": "seg_id_format_invalid",
                              "seg_id": seg_id,
                              "detail": "seg_id must be prefix+integer "
                                        "(S1..Sn / P1..Pn / 1..n)"})
        parsed.append((i, seg_id, key, page_pair,
                       collapse(source), translation))
        if seg_id in seen_ids:
            anomalies.append({"type": "duplicate_seg_id", "seg_id": seg_id,
                              "indices": [seen_ids[seg_id], i],
                              "detail": "same seg_id used twice"})
        else:
            seen_ids[seg_id] = i

    # contiguity: one prefix, numbers exactly 1..n in file order
    keys = [p[2] for p in parsed if p[2] is not None]
    if keys:
        prefixes = {k[0] for k in keys}
        if len(prefixes) > 1:
            anomalies.append({"type": "seg_id_mixed_prefixes",
                              "prefixes": sorted(prefixes),
                              "detail": "seg_ids use several prefixes; use one "
                                        "consistent prefix"})
        else:
            nums = [k[1] for k in keys]
            expected = list(range(1, len(nums) + 1))
            if nums != expected:
                gaps = sorted(set(expected) - set(nums))
                if gaps:
                    anomalies.append({"type": "seg_id_gap",
                                      "missing_numbers": gaps,
                                      "detail": "sequence numbers missing "
                                                "(dropped segments)"})
                if len(nums) != len(set(nums)):
                    dup = sorted({n for n in nums if nums.count(n) > 1})
                    anomalies.append({"type": "seg_id_duplicate_number",
                                      "numbers": dup,
                                      "detail": "sequence number reused"})
                if nums != sorted(nums):
                    anomalies.append({"type": "seg_id_not_in_order",
                                      "order": nums,
                                      "detail": "segment numbers not in "
                                                "ascending file order"})
    elif len(segments) > 0:
        anomalies.append({"type": "no_valid_seg_id",
                          "detail": "no segment has a valid integer seg_id"})

    # 1:1 pairing: no empty source / empty translation / duplicated source text
    src_texts = {}
    for i, seg_id, key, page_pair, src, trans in parsed:
        if not src.strip():
            anomalies.append({"type": "empty_source", "seg_id": seg_id,
                              "detail": "segment has empty source"})
        if src.strip() and not trans.strip():
            anomalies.append({"type": "empty_translation", "seg_id": seg_id,
                              "detail": "non-empty source but empty "
                                        "translation (use an explicit "
                                        "[未译：原因] marker instead of "
                                        "silence)"})
        if src.strip():
            if src in src_texts:
                anomalies.append({"type": "duplicate_source_text",
                                  "seg_id": seg_id,
                                  "other_seg_id": src_texts[src],
                                  "detail": "identical whole-segment source "
                                            "text appears twice"})
            else:
                src_texts[src] = seg_id

    # page monotonicity: (start, end) non-decreasing along file order
    prev = None
    for i, seg_id, key, page_pair, src, trans in parsed:
        if prev is not None and page_pair != (0, 0):
            if page_pair[0] < prev[0] or page_pair[1] < prev[1]:
                anomalies.append({"type": "page_not_monotonic",
                                  "seg_id": seg_id, "page": page_pair,
                                  "previous_page": prev,
                                  "detail": "page locator goes backwards; "
                                            "cross-page segments must be "
                                            "merged, not mis-ordered"})
        if page_pair != (0, 0):
            prev = page_pair

    # source verbatim in original (optional)
    if full_source is not None:
        for i, seg_id, key, page_pair, src, trans in parsed:
            if src.strip() and src not in full_source:
                anomalies.append({"type": "source_not_found_in_original",
                                  "seg_id": seg_id,
                                  "detail": "segment source does not occur "
                                            "verbatim in the original text "
                                            "(control chars stripped, "
                                            "whitespace collapsed)"})

    # advisories: sentence parity, continuation candidates
    for i, seg_id, key, page_pair, src, trans in parsed:
        if src.strip() and trans.strip():
            sc = en_sentence_count(src)
            zc = zh_sentence_count(trans)
            if abs(sc - zc) > 1:
                advisories.append({"type": "sentence_count_mismatch",
                                   "seg_id": seg_id,
                                   "source_sentences": sc,
                                   "translation_sentences": zc,
                                   "detail": "sentence boundaries may not be "
                                             "preserved"})
    for a in range(len(parsed) - 1):
        sa, sb = parsed[a][4].rstrip(), parsed[a + 1][4].lstrip()
        if (sa and sb and not re.search(r"[.!?;:)\"\u201d]\s*$", sa) and
                re.match(r"^[a-z0-9(\"]", sb)):
            advisories.append({"type": "possible_continuation",
                               "seg_id_a": parsed[a][1],
                               "seg_id_b": parsed[a + 1][1],
                               "detail": "segment ends mid-sentence and the "
                                         "next starts lowercase/digit; review "
                                         "cross-page/cross-column merge"})

    ok = not anomalies
    report = {
        "kind": "alignment_report",
        "ok": ok,
        "summary": {"n_segments": len(segments),
                    "n_anomalies": len(anomalies),
                    "n_advisories": len(advisories)},
        "anomalies": anomalies,
        "advisories": advisories,
    }
    if out_path:
        save_json(report, out_path)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def _fail(detail):
    rep = {"kind": "alignment_report", "ok": False, "error": detail}
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return rep


def selftest():
    import io
    import os
    import tempfile
    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        good = os.path.join(tmp, "good.json")
        bad = os.path.join(tmp, "bad.json")
        srcfile = os.path.join(tmp, "source.txt")
        para1 = "Quantum dots exhibit tunable emission. The band gap scales with size."
        para2 = "Encapsulation improved the stability to 40 percent under continuous illumination."
        para3 = "Conclusion: the approach is viable but not yet scalable."
        with open(srcfile, "w", encoding="utf-8") as f:
            f.write(para1 + "\n\n" + para2 + "\n\n" + para3 + "\n")

        json.dump([
            {"seg_id": "S1", "page": 1, "source": para1,
             "translation": "量子点表现出可调发射。带隙随尺寸变化。"},
            {"seg_id": "S2", "page": 1, "source": para2,
             "translation": "封装将稳定性提高到百分之四十（连续光照下）。"},
            {"seg_id": "S3", "page": 2, "source": para3,
             "translation": "结论：该方法可行，但尚不可扩展。"},
        ], open(good, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump([
            {"seg_id": "S1", "page": 2, "source": para1,
             "translation": "量子点表现出可调发射。"},
            {"seg_id": "S2", "page": 1, "source": para2,
             "translation": "封装将稳定性提高了。"},
            {"seg_id": "S2", "page": 1, "source": para2,
             "translation": "封装将稳定性提高了。"},
            {"seg_id": "S4", "page": 2, "source": "Fabricated sentence.",
             "translation": "编造的句子。"},
        ], open(bad, "w", encoding="utf-8"), ensure_ascii=False)

        old = sys.stdout
        sys.stdout = io.StringIO()
        r_good = check(good, srcfile)
        sys.stdout = old
        ok &= r_good["ok"] is True and r_good["summary"]["n_anomalies"] == 0

        old = sys.stdout
        sys.stdout = io.StringIO()
        r_bad = check(bad, srcfile)
        sys.stdout = old
        types = {a["type"] for a in r_bad["anomalies"]}
        ok &= r_bad["ok"] is False
        ok &= "duplicate_seg_id" in types
        ok &= "seg_id_gap" in types
        ok &= "page_not_monotonic" in types
        ok &= "duplicate_source_text" in types
        ok &= "source_not_found_in_original" in types
        print("self-test:", "PASS" if ok else "FAIL",
              {"clean_anomalies": r_good["summary"]["n_anomalies"],
               "corrupt_anomaly_types": sorted(types)})
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(
        description="segment alignment verifier for bilingual translation")
    ap.add_argument("--segments",
                    help="segments.json: list of {seg_id, source, translation, "
                         "page}")
    ap.add_argument("--source",
                    help="original full text file; when given, every segment "
                         "source must occur verbatim in it")
    ap.add_argument("-o", "--output", help="write report JSON to this path")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        sys.exit(selftest())
    if not args.segments:
        ap.error("--segments is required (or use --self-test)")
    try:
        rep = check(args.segments, args.source, args.output)
    except OSError as e:
        print(json.dumps({"kind": "alignment_report", "ok": False,
                          "error": "IO error: %s" % e}, ensure_ascii=False))
        sys.exit(1)
    return 0 if rep["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
