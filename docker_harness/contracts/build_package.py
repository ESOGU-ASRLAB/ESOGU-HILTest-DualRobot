#!/usr/bin/env python3
"""Builds IFARLAB's versioned contract package (task doc section 2.7, K6; VRD-01, INT-03).

    python3 contracts/build_package.py                 # -> ~/stlc_runs/contracts_dist/ifarlab-stlc-contracts-<V>.tar
    python3 contracts/build_package.py --out DIR       # another output dir (tests)
    python3 contracts/build_package.py --check         # build in memory, compare with the file in the output dir

Contents (at the archive root):
    schemas/*.schema.json      JSON Schemas (draft-07)
    verdict_engine.py          the verdict engine (standalone, stdlib only)
    rule_sets.json             the rule sets (thresholds), by rule_set_version
    vectors/**                 every test vector (test case + requirement; reset vectors included)
    examples/*.json            example files
    robot_capabilities.json    the approved robot contract (manifest.contract_sha256 = its sha256; from 1.2.1)
    README.md, CHANGELOG.md    how to verify and run, what changed
    MUTANT_SEMA.md             the canonical mutant schemas v1.0: meaning and example of every field (1.2.3)
    package.json               version, engine version, rule set versions, schema list, vector counts
    SHA256SUMS                 sha256 of every other file ("<sha256>  <path>", sorted; sha256sum -c)

Deterministic: the same inputs give the same bytes -- files sorted by path, every member
mtime = the package date (SOURCE_DATE below), uid/gid 0, no user/group names, mode 0644,
uncompressed POSIX tar. A package version is written once: building the same version from
other inputs is refused (raise PACKAGE_VERSION and add a CHANGELOG entry instead).
"""
import argparse
import calendar
import hashlib
import io
import json
import os
import sys
import tarfile

PACKAGE = "ifarlab-stlc-contracts"
PACKAGE_VERSION = "1.2.3"
PACKAGE_DATE = "2026-11-25"           # member mtime (UTC midnight of this date)

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HARNESS, "stlc_trace"))
import verdict_engine as ve  # noqa: E402

DEFAULT_OUT = os.path.expanduser("~/stlc_runs/contracts_dist")
SOURCE_DATE = calendar.timegm(tuple(int(x) for x in PACKAGE_DATE.split("-")) + (0, 0, 0))


class PackageError(Exception):
    pass


def _files_under(rel):
    base = os.path.join(HERE, rel)
    out = []
    for dp, dns, fns in os.walk(base):
        dns[:] = sorted(d for d in dns if d != "__pycache__")
        for fn in sorted(fns):
            if fn.endswith((".pyc", ".pyo")):
                continue
            full = os.path.join(dp, fn)
            out.append((os.path.relpath(full, HERE).replace(os.sep, "/"), full))
    return out


def collect():
    """[(archive path, bytes)] of every member except SHA256SUMS, sorted by path."""
    members = {}

    def add(path, full):
        with open(full, "rb") as f:
            members[path] = f.read()
    for path, full in _files_under("schemas") + _files_under("vectors") + _files_under("examples"):
        if path.endswith(".json"):
            add(path, full)
    add("verdict_engine.py", os.path.join(HARNESS, "stlc_trace", "verdict_engine.py"))
    add("rule_sets.json", os.path.join(HERE, "rule_sets.json"))
    add("robot_capabilities.json", os.path.join(HARNESS, "robot_capabilities.json"))
    add("README.md", os.path.join(HERE, "README.md"))
    add("CHANGELOG.md", os.path.join(HERE, "CHANGELOG.md"))
    add("MUTANT_SEMA.md", os.path.join(HERE, "MUTANT_SEMA.md"))
    changelog = members["CHANGELOG.md"].decode("utf-8")
    if "## %s " % PACKAGE_VERSION not in changelog:
        raise PackageError("CHANGELOG.md has no entry '## %s ...'" % PACKAGE_VERSION)
    schemas = []
    for path in sorted(p for p in members if p.startswith("schemas/")):
        doc = json.loads(members[path].decode("utf-8"))
        sv = ((doc.get("properties") or {}).get("schema_version") or {}).get("const")
        schemas.append({"name": path[len("schemas/"):-len(".schema.json")], "schema_version": sv,
                        "title": doc.get("title")})
    n_tc = len({p.split("/")[2] for p in members if p.startswith("vectors/test_case/")})
    n_req = len({p.split("/")[2] for p in members if p.startswith("vectors/requirement/")})
    rules = json.loads(members["rule_sets.json"].decode("utf-8"))
    meta = {"package": PACKAGE, "version": PACKAGE_VERSION, "date": PACKAGE_DATE,
            "engine_version": ve.ENGINE_VERSION, "rule_set_versions": sorted(rules["rule_sets"]),
            "default_rule_set_version": rules.get("default"),
            "schemas": schemas,
            "vectors": {"test_case": n_tc, "requirement": n_req, "total": n_tc + n_req},
            "expected_vector_run": "python3 verdict_engine.py vectors vectors -> vectors: %d passed, 0 failed"
                                   % (n_tc + n_req),
            "current_requirements_set_example": "examples/requirements.QCR-2026-11-24.json",
            "robot_contract": {"file": "robot_capabilities.json",
                               "sha256": hashlib.sha256(members["robot_capabilities.json"]).hexdigest(),
                               "approved": json.loads(members["robot_capabilities.json"].decode("utf-8"))
                               ["meta"]["approval"].get("approved"),
                               "note": "manifest.contract_sha256 must equal this sha256; the vectors use a fixed "
                                       "example contract sha256 (580d1637...) and are not affected"},
            "source": "IFARLAB docker_harness/contracts (single source, task doc section 2.7)"}
    members["package.json"] = (json.dumps(meta, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    return sorted(members.items())


def build_bytes():
    members = collect()
    sums = "".join("%s  %s\n" % (hashlib.sha256(data).hexdigest(), path) for path, data in members)
    members.append(("SHA256SUMS", sums.encode("utf-8")))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path, data in sorted(members):
            ti = tarfile.TarInfo(path)
            ti.size = len(data)
            ti.mtime = SOURCE_DATE
            ti.mode = 0o644
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ""
            tar.addfile(ti, io.BytesIO(data))
    return buf.getvalue(), sorted(p for p, _d in members)


def name():
    return "%s-%s.tar" % (PACKAGE, PACKAGE_VERSION)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    data, paths = build_bytes()
    sha = hashlib.sha256(data).hexdigest()
    path = os.path.join(a.out, name())
    if a.check:
        if not os.path.exists(path):
            print("%s: not built yet" % path)
            return 1
        with open(path, "rb") as f:
            same = f.read() == data
        print("%s: %s" % (path, "same bytes as the inputs" if same else "DIFFERS from the inputs"))
        return 0 if same else 1
    os.makedirs(a.out, exist_ok=True)
    if os.path.exists(path):
        with open(path, "rb") as f:
            old = f.read()
        if old != data:
            raise SystemExit("REFUSED: %s exists with other content (sha256 %s, now %s); a package version never "
                             "changes -- raise PACKAGE_VERSION and add a CHANGELOG entry"
                             % (path, hashlib.sha256(old).hexdigest(), sha))
        print("%s exists, same bytes (sha256 %s)" % (path, sha))
        return 0
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    with open(path + ".sha256", "w") as f:
        f.write("%s  %s\n" % (sha, name()))
    print("%s: %d files, %d bytes, sha256 %s" % (path, len(paths), len(data), sha))
    return 0


if __name__ == "__main__":
    sys.exit(main())
