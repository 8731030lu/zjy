#!/usr/bin/env python3
"""Generic output-contract verifier for the BUCT P1 challenges (stdlib only).

Checks that /app/output/result.json honors the case identity and the
output_contract carried by /input/case.json:

  1. both files exist and parse as JSON;
  2. result["case_id"] equals case["case_id"];
  3. every top-level key of case["output_contract"] is present in result
     (either at the root, or mirrored under result["answer"]), non-empty,
     or explicitly declared in result["missing_information"];
  4. result carries an honest status field.

Exit codes: 0 = pass, 1 = usage/IO error, 2 = contract violation.
Always prints a JSON report to stdout.

Usage:
  python verify_contract.py --case /input/case.json --result /app/output/result.json
  python verify_contract.py --self-test
"""
import argparse
import json
import os
import sys
import tempfile


def load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def check(case_path, result_path):
    problems = []
    missing = []
    empty = []
    case = result = None
    try:
        case = load(case_path)
    except Exception as e:
        return {"ok": False, "problems": ["case_unreadable"], "detail": str(e)}
    try:
        result = load(result_path)
    except Exception as e:
        return {"ok": False, "problems": ["result_unreadable"], "detail": str(e)}

    case_id = case.get("case_id")
    if not case_id:
        problems.append("case_id_missing_in_case")
    elif result.get("case_id") != case_id:
        problems.append("case_id_mismatch")

    contract = case.get("output_contract")
    if not isinstance(contract, dict):
        problems.append("output_contract_missing")
        return {"ok": False, "problems": problems}

    declared_missing = result.get("missing_information") or []
    if isinstance(declared_missing, dict):
        declared_missing = list(declared_missing.keys())

    answer = result.get("answer") if isinstance(result.get("answer"), dict) else {}

    for key in contract:
        root_ok = key in result and _nonempty(result[key])
        answer_ok = key in answer and _nonempty(answer[key])
        if root_ok or answer_ok:
            continue
        if key in declared_missing:
            missing.append(key)
            continue
        if key in result or key in answer:
            empty.append(key)
        else:
            missing.append(key)

    if missing:
        problems.append("missing_keys")
    if empty:
        problems.append("empty_keys")

    status = result.get("status") or result.get("parse_status") or result.get("case_status")
    if not status:
        problems.append("status_invalid")

    return {
        "ok": not problems,
        "case_id": case_id,
        "problems": problems,
        "missing_keys": missing,
        "empty_keys": empty,
        "status": status,
    }


def _nonempty(v):
    if v is None:
        return False
    if isinstance(v, (str, list, dict)):
        return len(v) > 0
    return True


def main():
    ap = argparse.ArgumentParser(description="verify result.json against output_contract")
    ap.add_argument("--case", help="path to /input/case.json")
    ap.add_argument("--result", help="path to /app/output/result.json")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return selftest()
    if not args.case or not args.result:
        ap.error("--case and --result are required (or use --self-test)")
    rep = check(args.case, args.result)
    print(json.dumps(rep, ensure_ascii=False))
    return 0 if rep["ok"] else 2


def selftest():
    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        case = os.path.join(tmp, "case.json")
        good = os.path.join(tmp, "good.json")
        bad = os.path.join(tmp, "bad.json")

        def w(p, o):
            with open(p, "w", encoding="utf-8") as f:
                json.dump(o, f, ensure_ascii=False)

        w(case, {"case_id": "c-1", "output_contract": {"summary": "", "authors": ""}})
        w(good, {"case_id": "c-1", "answer": {"summary": "x", "authors": "y"},
                 "status": "complete"})
        w(bad, {"case_id": "c-2",
                "missing_information": ["authors"], "status": "complete"})

        r1 = check(case, good)
        ok &= r1["ok"] is True and r1["problems"] == []
        r2 = check(case, bad)
        ok &= r2["ok"] is False and "case_id_mismatch" in r2["problems"]
        ok &= set(r2["missing_keys"]) == {"summary", "authors"}

        w(case, {"case_id": "c-3", "output_contract": {"tables": ""}})
        w(bad, {"case_id": "c-3", "tables": [], "status": "failed"})
        r3 = check(case, bad)
        ok &= r3["ok"] is False and "empty_keys" in r3["problems"]
        print("self-test:", "PASS" if ok else "FAIL",
              {"good": r1, "mismatch": r2, "empty": r3})
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
