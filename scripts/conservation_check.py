#!/usr/bin/env python3
"""Conservation verifier for literature translation (stdlib only).

Extracts fact-carrying items from each segment `source` and verifies each one
is preserved in the SAME segment's `translation`:

  * numbers with units (SI/chemical/percent, ranges like 2-3 um, x10 powers);
  * [n] / [n,m] / [n-m] citation markers (verbatim, incl. brackets);
  * formula numbers: Eq.(1), Equation (1), eqn (1), Eqs. (1)-(3), and bare
    parenthesized numbers (1) as formula-number candidates (hard by default;
    --no-bare-paren demotes bare parens to advisory);
  * figure/table/scheme numbers: Fig. 1, Figure 1b, Table 2, Scheme 3, 图1,
    表2. The NUMBER is conserved; the label may localize (Fig. -> 图,
    Table -> 表, Eq. -> 式).

Per item: found verbatim -> ok; found only after whitespace/full-width
normalization -> format_drift advisory (exit unaffected); not found ->
missing (hard, exit 2). Extra items (present in translation but not in
source) are advisories, as are likely-changed number/unit pairs and a
logical-marker checklist (negation/limitation word counts for manual check).

segments.json : [{"seg_id": "S1", "source": "...", "translation": "...",
                  "page": 1}, ...]

Exit codes: 0 = conserved, 1 = usage/IO error, 2 = hard violations found.

Usage:
  python conservation_check.py --segments SEGMENTS.json [-o REPORT.json] \
                               [--no-bare-paren]
  python conservation_check.py --self-test
"""
import argparse
import json
import re
import sys
from collections import Counter

CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_FW = "０１２３４５６７８９ａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ"
_HW = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
_FWTAB = str.maketrans(_FW, _HW)
_FWEXTRA = {"［": "[", "］": "]", "（": "(", "）": ")", "．": ".",
            "，": ",", "％": "%", "℃": "°C"}

# Units ordered longest-first so "mM" wins over "m", "cm2/Vs" over "cm".
UNITS = [
    "cm2/Vs", "cm\u00b2/Vs", "cm2/V·s", "kcal/mol", "kJ/mol",
    "cm\u22121", "cm-1", "nm\u22121", "nm-1", "s\u22121", "s-1",
    "µmol", "μmol", "mmol", "nmol", "µM", "μM", "nM", "pM",
    "µm", "μm", "nm", "pm", "µs", "μs", "ms", "µA", "μA", "mA",
    "µg", "μg", "ng", "pg", "µL", "μL", "mL", "L", "m3", "cm3",
    "mm3", "m2", "cm2", "mm2", "keV", "MeV", "GeV", "TeV",
    "kHz", "MHz", "GHz", "THz", "kPa", "MPa", "GPa", "TPa",
    "kDa", "Da", "a.u.", "mm", "cm", "km", "Å", "Å", "min",
    "eV", "Hz", "mV", "kV", "mW", "kW", "MJ", "kJ", "mM", "mg",
    "kg", "Pa", "bar", "bp", "kb", "Mb", "Gb", "rpm", "rps",
    "wt%", "vol%", "at%", "°C", "℃", "%", "‰", "percent", "per cent",
    "s", "h", "d", "K", "V", "A", "W", "J", "M", "g", "m",
]
UNIT_ALT = "|".join(
    re.escape(u) + (r"\b" if re.search(r"[A-Za-z0-9]$", u) else
                    r"(?![A-Za-z0-9])") for u in UNITS)
_UNIT_PLAIN = "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))
NUM = r"[+\-\u2212]?\d[\d,]{0,11}(?:\.\d+)?"
EXP = r"(?:\s*[×x*·]\s*10\s*[\u2212\-\u207b]?\d+)?"
RANGE_SEP = r"(?:\s*(?:[\u2013\u2014\-\u2212~±]|to)\s*)"
NUM_UNIT_RE = re.compile(
    r"(?<![0-9.,])(?:" + NUM + r"\s*(?:" + RANGE_SEP + NUM + r")?"
    + EXP + r"\s*(?:" + UNIT_ALT + r"))", re.IGNORECASE)
CITE_RE = re.compile(
    r"\[(?:\d{1,4}(?:\s*[,，、]\s*\d{1,4}|\s*[\u2013\u2014\-~]\s*\d{1,4})*)\]")
EQN_RE = re.compile(
    r"(?:Eq(?:uation)?s?\.?|eqn\.?)\s*[(（]?\s*"
    r"([AS]?\d{1,3}[a-z]?(?:\.\d{1,2})?"
    r"(?:\s*(?:[\u2013\u2014\-~]|and|,|to)\s*[AS]?\d{1,3}[a-z]?(?:\.\d{1,2})?)*)"
    r"[)）]?", re.IGNORECASE)
PAREN_NUM_RE = re.compile(r"[(（]([AS]?\d{1,3}[a-z]?(?:\.\d{1,2})?)[)）]")
FIGTAB_RE = re.compile(
    r"\b(Fig(?:ure)?s?|Table|Scheme|Chart|Panel|Algorithm)s?\.?\s*"
    r"([A-Z]?\d{1,3}[a-z]?(?:\s*(?:[\u2013\u2014\-~]|and|,)\s*"
    r"[A-Z]?\d{1,3}[a-z]?)*)"
    r"|(图|表|方案|算法)\s*"
    r"([A-Z]?\d{1,3}[a-z]?(?:\s*(?:[\u2013\u2014\-~]|和|、|,)\s*"
    r"[A-Z]?\d{1,3}[a-z]?)*)",
    re.IGNORECASE)
NUM_TOKEN = re.compile(r"[A-Z]?\d{1,3}[a-z]?(?:\.\d{1,2})?")
LABEL_KIND = {"fig": "fig", "figure": "fig", "figs": "fig", "figures": "fig",
              "table": "table", "tables": "table", "scheme": "scheme",
              "schemes": "scheme", "chart": "chart", "charts": "chart",
              "panel": "panel", "panels": "panel", "algorithm": "algorithm",
              "algorithms": "algorithm", "图": "fig", "表": "table",
              "方案": "scheme", "算法": "algorithm"}
FIG_LABELS = r"(?:Fig\.?|Figs?\.?|Figure\.?|Figures?\.?|图)"
TABLE_LABELS = r"(?:Table\.?|Tables?\.?|表)"
EQN_LABELS = r"(?:Eq\.?|Eqs?\.?|Eqn\.?|Equation\.?|Equations?\.?|式|公式|方程(?:式)?)"

MARKERS = ["not", "no", "none", "never", "neither", "nor", "without",
           "except", "unless", "only", "unlike", "although", "though",
           "however", "yet", "but", "despite", "whereas", "while",
           "in contrast", "rather than", "up to", "at most", "at least",
           "limited to", "restricted to", "fail to", "cannot", "absence",
           "absent", "rarely", "slightly"]


def clean(s):
    return CONTROL_RE.sub(" ", str(s or ""))


def norm(s):
    """Casefold, full-width -> half-width, collapse whitespace."""
    t = clean(s).lower().translate(_FWTAB)
    for k, v in _FWEXTRA.items():
        t = t.replace(k, v)
    t = t.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    return re.sub(r"\s+", " ", t).strip()


def soft(s):
    """norm + whitespace removed, × -> x, ℃ -> °C (whitespace-tolerant)."""
    t = norm(s).replace("×", "x").replace("·", "x")
    return re.sub(r"\s+", "", t)


def load_text(path):
    with open(path, encoding="utf-8-sig") as f:
        return f.read()


def save_json(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _split_numbers(nums):
    out = []
    for num in re.findall(r"[A-Z]?\d{1,3}[a-z]?(?:\.\d{1,2})?", nums):
        out.append(num.lower())
    return out


def scan_items(text, page, seg_id):
    """Extract (category, token, raw) items from one text."""
    t = clean(text)
    items = []
    for m in NUM_UNIT_RE.finditer(t):
        items.append(("number_unit", soft(m.group(0)), m.group(0).strip(),
                      m.start()))
    for m in CITE_RE.finditer(t):
        items.append(("citation", soft(m.group(0)), m.group(0).strip(),
                      m.start()))
    for m in EQN_RE.finditer(t):
        for num in _split_numbers(m.group(1)):
            items.append(("formula", "eq:" + num, m.group(0).strip(),
                          m.start()))
    for m in PAREN_NUM_RE.finditer(t):
        items.append(("formula_bare", "paren:" +
                      m.group(1).lower(), m.group(0).strip(), m.start()))
    for m in FIGTAB_RE.finditer(t):
        if m.group(1) is not None:
            label, nums = m.group(1), m.group(2)
        else:
            label, nums = m.group(3), m.group(4)
        kind = LABEL_KIND.get(label.lower(), "fig")
        for num in _split_numbers(nums):
            items.append(("figure_table", "%s:%s" % (kind, num),
                          m.group(0).strip(), m.start()))
    # overlap resolution: sort by start (earlier category wins), drop overlaps
    items.sort(key=lambda x: (x[3], -len(x[2])))
    kept, last_end = [], -1
    for it in items:
        start, end = it[3], it[3] + len(it[2])
        if start >= last_end:
            kept.append(it)
            last_end = max(last_end, end)
    return kept


def _count_soft(token, trans_soft):
    pat = re.compile(r"(?<![0-9.,a-z])" + re.escape(token) +
                     r"(?![0-9.,a-z])", re.IGNORECASE)
    return len(pat.findall(trans_soft))


def _count_verbatim(token_raw, trans_raw):
    tok = norm(token_raw)
    return len(re.findall(re.escape(tok), trans_raw, re.IGNORECASE))


def _label_num_count(number, labels, trans_raw):
    pat = re.compile(labels + r"\s*[.．]?\s*[(（]?\s*" + re.escape(number) +
                     r"\s*[)）]?", re.IGNORECASE)
    return len(pat.findall(trans_raw))


def _paren_num_count(number, trans_raw):
    pat = re.compile(r"[(（]\s*" + re.escape(number) + r"\s*[)）]",
                     re.IGNORECASE)
    return len(pat.findall(trans_raw))


def _unit_of(token):
    m = re.search(r"(" + _UNIT_PLAIN + r")$", token, re.IGNORECASE)
    return m.group(1) if m else None


def check(segments_path, out_path=None, no_bare_paren=False):
    try:
        segments = json.loads(load_text(segments_path))
    except OSError:
        raise
    except Exception as e:
        return _fail("segments_unreadable: %s" % e)
    if not isinstance(segments, list):
        return _fail("segments must be a JSON list of "
                     "{seg_id, source, translation, page} objects")

    missing, drift, extra, likely_changed, advisories = [], [], [], [], []
    seg_reports = []
    src_markers, trans_markers = Counter(), Counter()

    for i, seg in enumerate(segments):
        if not isinstance(seg, dict):
            advisories.append("segment %d is not an object; skipped" % i)
            continue
        seg_id = seg.get("seg_id", "seg#%d" % i)
        page = seg.get("page", None)
        source = clean(seg.get("source", ""))
        translation = clean(seg.get("translation", ""))
        if not isinstance(source, str) or not isinstance(translation, str):
            advisories.append("segment %s has non-string fields; skipped"
                              % seg_id)
            continue
        raw_t = norm(translation)
        soft_t = soft(translation)

        src_items = scan_items(source, page, seg_id)
        src_by_cat = {}
        for cat, token, raw, start in src_items:
            src_by_cat.setdefault(cat, Counter())[token] += 1
        trans_items = scan_items(translation, page, seg_id)
        trans_by_cat = {}
        for cat, token, raw, start in trans_items:
            trans_by_cat.setdefault(cat, Counter())[token] += 1

        seg_missing, seg_drift, seg_extra = [], [], []

        for cat, token, raw, start in src_items:
            if cat == "formula_bare" and no_bare_paren:
                src_count = src_by_cat[cat][token]
                found = _paren_num_count(token[len("paren:"):], raw_t)
                if found < src_count:
                    advisories.append(
                        {"seg_id": seg_id, "category": cat, "token": token,
                         "detail": "bare parenthesized number not conserved "
                                   "(advisory because --no-bare-paren)"})
                continue
            src_count = src_by_cat[cat][token]
            if cat in ("number_unit", "citation"):
                verbatim = _count_verbatim(raw, raw_t)
                soft_count = _count_soft(token, soft_t)
                if verbatim >= src_count:
                    continue
                if soft_count >= src_count:
                    seg_drift.append({"seg_id": seg_id, "page": page,
                                      "category": cat, "token": token,
                                      "detail": "conserved after whitespace/"
                                                "full-width normalization; "
                                                "check formatting"})
                    continue
                seg_missing.append({"seg_id": seg_id, "page": page,
                                    "category": cat, "token": token,
                                    "source": raw, "offset": start,
                                    "count_missing":
                                        src_count - soft_count})
                if cat == "number_unit":
                    unit = _unit_of(token)
                    if unit:
                        same_unit = [t for t in trans_by_cat.get(
                            "number_unit", {}) if _unit_of(t) == unit]
                        if same_unit:
                            likely_changed.append(
                                {"seg_id": seg_id, "page": page,
                                 "unit": unit, "source_token": token,
                                 "translation_tokens": sorted(same_unit),
                                 "detail": "same unit present with a different "
                                           "value; likely a changed number"})
            elif cat in ("formula", "formula_bare"):
                number = token.split(":", 1)[1]
                src_count = src_by_cat[cat][token]
                found = _paren_num_count(number, raw_t)
                if cat == "formula":
                    found += _label_num_count(number, EQN_LABELS, raw_t)
                if found < src_count:
                    seg_missing.append({"seg_id": seg_id, "page": page,
                                        "category": cat, "token": token,
                                        "source": raw, "offset": start,
                                        "count_missing": src_count - found})
            elif cat == "figure_table":
                number = token.split(":", 1)[1]
                kind = token.split(":", 1)[0]
                labels = (FIG_LABELS if kind == "fig" else
                          TABLE_LABELS if kind == "table" else
                          r"(?:Scheme\.?|Schemes?\.?|方案|图|表)")
                src_count = src_by_cat[cat][token]
                found = _label_num_count(number, labels, raw_t)
                if found < src_count:
                    seg_missing.append({"seg_id": seg_id, "page": page,
                                        "category": cat, "token": token,
                                        "source": raw, "offset": start,
                                        "count_missing": src_count - found})

        for cat in ("number_unit", "citation"):
            for token, cnt in (trans_by_cat.get(cat) or {}).items():
                extra_cnt = cnt - (src_by_cat.get(cat) or {}).get(token, 0)
                if extra_cnt > 0:
                    seg_extra.append({"seg_id": seg_id, "page": page,
                                      "category": cat, "token": token,
                                      "count_extra": extra_cnt,
                                      "detail": "present in translation but "
                                                "not in source; verify"})

        low = source.lower()
        for mk in MARKERS:
            cnt = len(re.findall(r"(?<![a-z])" + re.escape(mk) + r"(?![a-z])",
                                 low))
            if cnt:
                src_markers[mk] += cnt
        low_t = translation.lower()
        for mk in MARKERS:
            cnt = len(re.findall(r"(?<![a-z])" + re.escape(mk) + r"(?![a-z])",
                                 low_t))
            if cnt:
                trans_markers[mk] += cnt

        missing.extend(seg_missing)
        drift.extend(seg_drift)
        extra.extend(seg_extra)
        seg_reports.append({
            "seg_id": seg_id, "page": page,
            "source_items": {c: dict(sorted(t.items()))
                             for c, t in sorted(src_by_cat.items())},
            "translation_items": {c: dict(sorted(t.items()))
                                  for c, t in sorted(trans_by_cat.items())},
            "missing": seg_missing, "format_drift": seg_drift,
            "extra": seg_extra})

    if no_bare_paren:
        advisories.append("bare parenthesized numbers were checked as "
                          "advisory only (--no-bare-paren)")
    ok = not missing
    report = {
        "kind": "conservation_report",
        "ok": ok,
        "summary": {
            "n_segments": len(segments),
            "n_missing": len(missing),
            "n_format_drift": len(drift),
            "n_extra": len(extra),
            "n_likely_changed": len(likely_changed),
        },
        "missing": missing,
        "format_drift": drift,
        "extra": extra,
        "likely_changed": likely_changed,
        "advisories": advisories,
        "logical_markers": {
            "source_counts": dict(sorted(src_markers.items())),
            "translation_counts": dict(sorted(trans_markers.items())),
            "advisory": ("marker counts are a hand-check checklist; English "
                         "markers do not transfer to Chinese 1:1"),
        },
        "segments": seg_reports,
    }
    if out_path:
        save_json(report, out_path)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def _fail(detail):
    rep = {"kind": "conservation_report", "ok": False, "error": detail}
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
        src = ("The film thickness was 3.5 nm with a roughness of 0.2 nm. "
               "The yield fell to 70% only when the bias reached 1.2 V. "
               "Prior work [12] and [12, 14] reported Eq. (2a) as in (1); "
               "see Fig. 3 and Table 1.")
        trans = ("薄膜厚度为 3.5 nm，粗糙度为 0.2 nm；仅当偏压达到 1.2 V 时"
                 "产率降至 70%。此前工作 [12] 与 [12, 14] 报道了式 (2a)，"
                 "如 (1) 所示；见图 3 和表 1。")
        json.dump([{"seg_id": "S1", "page": 1, "source": src,
                    "translation": trans}], open(good, "w", encoding="utf-8"),
                  ensure_ascii=False)
        bad_trans = trans.replace("3.5 nm", "3.4 nm") \
                         .replace("[12, 14]", "[12, 15]") \
                         .replace("(2a)", "(2b)") \
                         .replace("(1)", "(9)") \
                         .replace("图 3", "图 4")
        json.dump([{"seg_id": "S1", "page": 1, "source": src,
                    "translation": bad_trans}], open(bad, "w", encoding="utf-8"),
                  ensure_ascii=False)

        old = sys.stdout
        sys.stdout = io.StringIO()
        r_good = check(good)
        sys.stdout = old
        ok &= r_good["ok"] is True and r_good["summary"]["n_missing"] == 0

        old = sys.stdout
        sys.stdout = io.StringIO()
        r_bad = check(bad)
        sys.stdout = old
        cats = {m["category"] for m in r_bad["missing"]}
        ok &= r_bad["ok"] is False
        ok &= "number_unit" in cats
        ok &= "citation" in cats
        ok &= "formula" in cats
        ok &= "figure_table" in cats
        ok &= any(m["token"] == "eq:2a" for m in r_bad["missing"])
        ok &= any(m["token"] == "paren:1" for m in r_bad["missing"])
        ok &= len(r_bad["likely_changed"]) >= 1
        print("self-test:", "PASS" if ok else "FAIL",
              {"clean_missing": r_good["summary"]["n_missing"],
               "corrupt_missing_categories": sorted(cats),
               "likely_changed": r_bad["summary"]["n_likely_changed"]})
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(
        description="conservation verifier for literature translation")
    ap.add_argument("--segments",
                    help="segments.json: list of {seg_id, source, translation, "
                         "page}")
    ap.add_argument("-o", "--output", help="write report JSON to this path")
    ap.add_argument("--no-bare-paren", action="store_true",
                    help="demote bare parenthesized numbers to advisory "
                         "(keep Eq./Equation-prefixed formula numbers hard)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        sys.exit(selftest())
    if not args.segments:
        ap.error("--segments is required (or use --self-test)")
    try:
        rep = check(args.segments, args.output, args.no_bare_paren)
    except OSError as e:
        print(json.dumps({"kind": "conservation_report", "ok": False,
                          "error": "IO error: %s" % e}, ensure_ascii=False))
        sys.exit(1)
    return 0 if rep["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
