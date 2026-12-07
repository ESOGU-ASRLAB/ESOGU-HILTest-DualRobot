"""Release candidate exit criteria (REL-01) and the promotion gate (REL-03, TWN-04, AT-06),
the part that can be done in simulation (task doc Gorev 12 / IP4; the real cell is out of
scope on 2026-11-23: nothing is installed, nothing is rolled back -- only the gate's
DECISION and its reasons are recorded).

rc_check(VERSION): every criterion with status
    met | not_met | not_measured | out_of_scope   and the reason.
  C1 every mandatory QCR PASS (verification_level twin, current QCR set, today's identity);
     desired QCRs that are not PASS are listed (desired_not_pass) and never block (2026-11-24)
  C2 requirement coverage 100 %
  C3 acceptance criterion coverage 100 %
  C4 no open critical/high defect (defect records not fixed by this version or an earlier one)
  C5 mutation score at threshold           -> not_measured (ASRLab measures it; never PASS here)
  C6 valid twin_fidelity record            -> out_of_scope (no real cell; never PASS here)
  eligible = every criterion met (so never in simulation); simulation_criteria_met = C1..C4 met.

promotion_gate(VERSION): CLOSED unless
  - a promotion record exists for an RC report of this SUT version,
  - the stored RC report's sha256 equals promotion.rc_report_sha256,
  - C1..C4 are met NOW (a changed twin_config makes the decisions STALE -> C1 not met).
  When all hold the decision is OPEN_SIMULATION_SCOPE: the gate would let the version go to the
  real cell if C5/C6 were met; they are not checked here. Every decision is written once to
  records_root/promotion_gate/<GATE id>.json.
"""
import datetime
import json
import os

from . import archive

SEVERE = ("critical", "high")
OPEN_STATES = ("open",)


def _ancestors(db, sut_id, version):
    out, v = [], version
    while v:
        out.append(v)
        r = db.execute("SELECT previous_version FROM sut_releases WHERE sut_id = ? AND version = ?", (sut_id, v)).fetchone()
        v = r[0] if r else None
        if v in out:
            break
    return out


def rc_check(cfg, sut_version, db=None):
    from . import index
    own = db is None
    db = db or index.connect(cfg)
    try:
        reqs = index.current_requirements(cfg)
        rep = index.requirement_report(cfg, sut_version, db, reqs)
        crit = []

        def add(cid, name, status, detail):
            crit.append({"id": cid, "criterion": name, "status": status, "detail": detail})

        rce = rep["release_candidate_exit"]
        mand = [r["id"] for r in reqs["requirements"] if r.get("priority") == "mandatory"]
        bad = [(b["requirement_id"], b["status"]) for b in rce["mandatory_not_pass"]]
        if rep["set_problems"]:
            add("C1", "every mandatory QCR PASS (twin)", "not_met", "invalid QCR set: " + "; ".join(rep["set_problems"]))
        else:
            add("C1", "every mandatory QCR PASS (twin)", "met" if rce["mandatory_all_pass"] else "not_met",
                ("%d mandatory QCR, all PASS" % len(mand)) if rce["mandatory_all_pass"] else
                ("no mandatory QCR in the set" if not mand else "not PASS: " + ", ".join("%s %s" % b for b in bad)))
        r = rep["ratios"]
        add("C2", "requirement coverage 100 %", "met" if r["coverage"] == 1 else "not_met",
            "%s/%s covered" % (r["covered"], r["requirements_total"]))
        if r["acceptance_total"] == 0:
            add("C3", "acceptance criterion coverage 100 %", "met", "the set has no acceptance criterion")
        else:
            add("C3", "acceptance criterion coverage 100 %", "met" if r["acceptance_coverage"] == 1 else "not_met",
                "%s/%s acceptance criteria checked in a valid run" % (r["acceptance_checked"], r["acceptance_total"]))
        sut_id = cfg["sut"]["sut_id"]
        chain = _ancestors(db, sut_id, sut_version)
        fixed = {row[0] for row in db.execute(
            "SELECT defect_id FROM sut_fixes WHERE sut_id = ? AND version IN (%s)" % ",".join("?" * len(chain)),
            [sut_id] + chain)} if chain else set()
        open_severe = [dict(row) for row in db.execute(
            "SELECT defect_id, severity, status, sut_version FROM defects WHERE status IN (%s) AND severity IN (%s)"
            % (",".join("?" * len(OPEN_STATES)), ",".join("?" * len(SEVERE))), OPEN_STATES + SEVERE)]
        open_severe = [d for d in open_severe if d["defect_id"] not in fixed]
        add("C4", "no open critical/high defect", "met" if not open_severe else "not_met",
            "none open" if not open_severe else "open: " + ", ".join("%s (%s)" % (d["defect_id"], d["severity"]) for d in open_severe))
        add("C5", "mutation score at threshold", "not_measured",
            "mutation analysis is ASRLab's (GEN-06); no score has been received -- not counted as PASS")
        add("C6", "valid twin_fidelity record", "out_of_scope",
            "the real cell is out of scope (2026-11-23); no twin_fidelity record exists -- not counted as PASS")
        sim_ok = all(c["status"] == "met" for c in crit if c["id"] in ("C1", "C2", "C3", "C4"))
        return {"schema_version": "1.0", "sut_version": sut_version, "requirements_set_version": reqs["requirements_set_version"],
                "checked_at": archive.now_iso(), "criteria": crit, "simulation_criteria_met": sim_ok,
                "eligible": all(c["status"] == "met" for c in crit),
                "desired_not_pass": rce["desired_not_pass"],
                "mandatory_without_test_case": rep["mandatory_without_test_case"],
                "requirements": [{k: q.get(k) for k in ("requirement_id", "priority", "type", "status", "reason")}
                                 for q in rep["requirements"]]}
    finally:
        if own:
            db.close()


def gate_root(cfg):
    from . import records
    return os.path.join(records.root(cfg), "promotion_gate")


def promotion_gate(cfg, sut_version, note=None):
    """The gate's decision now; written once. Returns the decision document."""
    from . import index, records
    db = index.connect(cfg)
    try:
        reasons = []
        prm = db.execute("SELECT p.* FROM promotions p JOIN rc_reports r ON r.rc_id = p.rc_id WHERE r.sut_version = ? "
                         "ORDER BY p.date DESC LIMIT 1", (sut_version,)).fetchone()
        rc = None
        if prm is None:
            reasons.append("no promotion record (PRM) for an RC report of SUT %s" % sut_version)
        else:
            prm = dict(prm)
            rc = db.execute("SELECT * FROM rc_reports WHERE rc_id = ?", (prm["rc_id"],)).fetchone()
            rc = dict(rc) if rc else None
            if rc is None:
                reasons.append("RC report %s not stored" % prm["rc_id"])
            elif rc["sha256"] != prm["rc_report_sha256"]:
                reasons.append("promotion %s approves RC report sha256 %s, stored %s has %s"
                               % (prm["promotion_id"], prm["rc_report_sha256"][:12], rc["rc_id"], rc["sha256"][:12]))
            if not (prm.get("approved_by") or "").strip():
                reasons.append("promotion %s has no approver" % prm["promotion_id"])
        chk = rc_check(cfg, sut_version, db)
        for c in chk["criteria"]:
            if c["id"] in ("C1", "C2", "C3", "C4") and c["status"] != "met":
                reasons.append("%s %s: %s" % (c["id"], c["criterion"], c["detail"]))
        decision = "CLOSED" if reasons else "OPEN_SIMULATION_SCOPE"
        now = datetime.datetime.now()
        gid = "GATE-%s-%s" % (sut_version, now.strftime("%Y%m%dT%H%M%S%f"))
        doc = {"schema_version": "1.0", "gate_id": gid, "sut_version": sut_version, "decided_at": archive.now_iso(),
               "decision": decision, "reasons": reasons,
               "promotion_id": prm["promotion_id"] if prm else None, "rc_id": rc["rc_id"] if rc else None,
               "rc_check": chk,
               "not_checked_here": ["C5 mutation score (not measured)", "C6 twin_fidelity (real cell out of scope)",
                                    "installation, smoke test, rollback (real cell out of scope)"],
               "note": note}
        d = gate_root(cfg)
        os.makedirs(d, exist_ok=True)
        archive.write_once(os.path.join(d, gid + ".json"), archive.dumps(doc).encode())
        return doc
    finally:
        db.close()


def gate_history(cfg, sut_version=None):
    d = gate_root(cfg)
    out = []
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        with open(os.path.join(d, n), encoding="utf-8") as f:
            g = json.load(f)
        if sut_version is None or g["sut_version"] == sut_version:
            out.append({k: g[k] for k in ("gate_id", "sut_version", "decided_at", "decision", "reasons", "promotion_id", "rc_id")})
    return out
