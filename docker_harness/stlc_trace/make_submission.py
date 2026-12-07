#!/usr/bin/env python3
"""Builds a manifest-based submission from a test file (for IFARLAB's own tests and
as a reference for ASRLab's manifest generator).

    python3 make_submission.py SRC.py --submission-id S-2026-11-23-0001 --out DIR --sut 1.0.0 \
        --test 'test_motion_004_pose3_left:MOTION_004:QCR-001,QCR-002:reach' \
        [--test 'test_motion_010_reject_beyond_limit:MOTION_010:QCR-003:reject:joint_limit'] \
        [--provider P --model M --quality pass|fail]

--test FUNCTION:TEST_CASE_ID:QCR1,QCR2:reach|reject|accept[:expected_reason]  (in file order)
The oracle (joint tolerance) is copied from the linked functional QCR (decision 20).
The SUT reference is read from the SUT store of the current config (--sut VERSION).
Writes <submission_id>__<first tc>[+N]__<short>.py and .manifest.json; prints the .py path.
"""
import argparse
import datetime
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--submission-id", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--test", action="append", required=True)
    ap.add_argument("--requirements")
    ap.add_argument("--sut", required=True, help="registered SUT version")
    ap.add_argument("--contract", default=os.path.join(HERE, "..", "robot_capabilities.json"))
    ap.add_argument("--provider", default="ifarlab-test")
    ap.add_argument("--model", default="hand-written")
    ap.add_argument("--quality", default="pass", choices=("pass", "fail"))
    ap.add_argument("--joint-tolerance", type=float)
    a = ap.parse_args()
    sys.path.insert(0, os.path.dirname(HERE))
    from stlc_trace import config, sut as sut_mod
    cfg = config.load()
    reg = sut_mod.get(cfg, cfg["sut"]["sut_id"], a.sut)
    if reg is None:
        sys.exit("SUT %s is not registered (python3 -m stlc_trace sut-list)" % a.sut)
    req = json.load(open(a.requirements or cfg["requirements_path"]))
    by_id = {r["id"]: r for r in req["requirements"]}
    code = open(a.src, "rb").read()
    tests = []
    for spec in a.test:
        parts = spec.split(":")
        func, tc, reqs, outcome = parts[:4]
        t = {"function": func, "test_case_id": tc, "test_case_version": "1.0", "requirements": reqs.split(","),
             "expected_outcome": outcome}
        if len(parts) > 4 and parts[4]:
            t["expected_reason"] = parts[4]
        for rid in t["requirements"]:                   # oracle from the requirement (decision 20)
            r = by_id.get(rid, {})
            if r.get("expected_outcome"):
                for k in ("expected_reason", "oracle"):
                    if k in r:
                        t[k] = r[k]
        if outcome == "reach" and a.joint_tolerance and "oracle" not in t:
            t["oracle"] = {"joint_tolerance_rad": a.joint_tolerance}
        tests.append(t)
    man = {
        "schema_version": "1.0",
        "submission_id": a.submission_id,
        "code_sha256": hashlib.sha256(code).hexdigest(),
        "requirements_set_version": req["requirements_set_version"],
        "contract_sha256": hashlib.sha256(open(a.contract, "rb").read()).hexdigest(),
        "sut": {"sut_id": reg["sut_id"], "version": reg["version"], "source_sha256": reg["source_sha256"]},
        "generation": {"provider": a.provider, "model": a.model, "model_version": None, "temperature": None,
                       "prompt_sha256": None,
                       "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")},
        "code_quality": {"validator": "pass", "lint": "not_run", "verdict": a.quality},
        "tests": tests,
    }
    first = tests[0]
    short = first["function"][len("test_%s_" % first["test_case_id"].lower()):]
    more = "+%d" % (len(tests) - 1) if len(tests) > 1 else ""
    stem = "%s__%s%s__%s" % (a.submission_id, first["test_case_id"], more, short)
    os.makedirs(a.out, exist_ok=True)
    py = os.path.join(a.out, stem + ".py")
    with open(py, "wb") as f:
        f.write(code)
    with open(os.path.join(a.out, stem + ".manifest.json"), "w") as f:
        json.dump(man, f, indent=2)
        f.write("\n")
    print(py)
    return 0


if __name__ == "__main__":
    sys.exit(main())
