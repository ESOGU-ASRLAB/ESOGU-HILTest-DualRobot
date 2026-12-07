"""Admission check of a submission (test file + manifest) before anything runs.

A submission that fails any check is REJECTED with every reason, archived under
rejected/, answered with <submission_id>__REJECTED.result.tar and never run. A
REJECTED submission is not a robotic FAIL.

Checks (task doc Gorev 3, EXE-01, INT-02, TRC-03); each is one entry of
checks[] in admission.json and in the REJECTED result.json:
  manifest_schema   manifest.json valid against contracts/schemas/manifest.schema.json
  code_sha256       1. sha256(code bytes) == manifest.code_sha256
  ast               2. every manifest function is in the code and every collected test is
                       in the manifest; no duplicate function or test_case_id; function
                       names follow test_<test_case_id lower>_<short_name>
  file_name         3. <submission_id>__<first test_case_id>[+N]__<short_name>.py, and
                       <same>.manifest.json next to it
  requirements      4. every requirement id is in the current requirements.json, the
                       set version and contract_sha256 are the current ones, every test case
                       is linked to at least one QCR, acceptance criteria use known metrics
  oracle            5. expected_outcome / expected_reason / oracle equal the requirement's
                       definition (decision 20)
  sut               6. manifest.sut is a registered SUT version with the same source_sha256
  scenario          7. every scenario_id is in the scenario catalog
  validator         8. validate_generated.py passes here as well (IFARLAB does not trust the sender)
  safety            IFARLAB-only: no dynamic import / exec / eval / open / builtins tricks
                    the validator's import list does not see
"""
import ast
import json
import os
import re
import subprocess
import sys

from . import archive
from . import sut as sut_mod
from . import verdict_engine as ve

NAME_RE = re.compile(r"^(S-\d{4}-\d{2}-\d{2}-\d{4})__([A-Z][A-Z0-9]*_\d{3})(?:\+(\d+))?__([a-z0-9_]{1,40})\.py$")
LEGACY_RE = re.compile(r"^exec-[0-9a-f]{32}\.py$")
CHECKS = ("manifest_schema", "code_sha256", "ast", "file_name", "requirements", "oracle", "sut", "scenario",
          "validator", "safety")

# Calls and names the validator's import allow-list does not catch.
FORBIDDEN_CALLS = {"__import__", "exec", "eval", "compile", "open", "globals", "locals", "vars",
                   "getattr", "setattr", "delattr", "breakpoint", "input"}
FORBIDDEN_NAMES = {"__builtins__", "__loader__", "__spec__", "importlib", "builtins"}
FORBIDDEN_ATTRS = {"__subclasses__", "__globals__", "__code__", "__bases__", "__mro__", "__dict__",
                   "__import__", "__builtins__", "system", "popen"}

# Legacy manifest field names (CODEX TASK) translated on read (task doc 2.3).
LEGACY_FIELDS = {"contract": "contract_sha256"}
LEGACY_TEST_FIELDS = {"oracle_params": "oracle"}


def manifest_path_for(code_path):
    return code_path[:-3] + ".manifest.json" if code_path.endswith(".py") else code_path + ".manifest.json"


def load_schema(cfg, name):
    with open(os.path.join(cfg["schemas_dir"], name + ".schema.json"), encoding="utf-8") as f:
        return json.load(f)


def schema_errors(cfg, name, doc):
    import jsonschema
    v = jsonschema.Draft7Validator(load_schema(cfg, name))
    return ["%s: %s" % ("/".join(str(p) for p in e.absolute_path) or "(root)", e.message)
            for e in sorted(v.iter_errors(doc), key=lambda e: list(e.absolute_path))]


def translate_legacy_names(man):
    """oracle_params -> oracle, contract -> contract_sha256 (only when the new name is absent)."""
    man = dict(man)
    for old, new in LEGACY_FIELDS.items():
        if old in man and new not in man:
            man[new] = man.pop(old)
    tests = []
    for t in man.get("tests", []) if isinstance(man.get("tests"), list) else []:
        t = dict(t) if isinstance(t, dict) else t
        if isinstance(t, dict):
            for old, new in LEGACY_TEST_FIELDS.items():
                if old in t and new not in t:
                    t[new] = t.pop(old)
        tests.append(t)
    if "tests" in man and isinstance(man["tests"], list):
        man["tests"] = tests
    return man


def code_tests(tree):
    """Names of the test functions pytest would collect: top-level test_* and
    test_* methods of top-level Test* classes. Returns (names in order, duplicates)."""
    names, dups = [], []

    def add(n):
        (dups if n in names else names).append(n)

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            add(node.name)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith("test"):
                    add(sub.name)
    return names, dups


def unsafe_constructs(tree):
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
            out.append("line %d: call to %s()" % (node.lineno, node.func.id))
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            out.append("line %d: use of %s" % (node.lineno, node.id))
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTRS:
            out.append("line %d: attribute .%s" % (node.lineno, node.attr))
    return sorted(set(out), key=lambda s: int(s.split()[1].rstrip(":")))


def run_validator(cfg, code_path):
    try:
        p = subprocess.run([sys.executable, "-I", cfg["validator_path"], code_path,
                            "--caps", cfg["contract_path"]],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    except subprocess.TimeoutExpired:
        return False, "validate_generated.py timed out"
    out = p.stdout.decode("utf-8", "replace").strip()
    return p.returncode == 0, out


def load_catalog(cfg):
    p = cfg.get("scenario_catalog_path")
    if not p or not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


class Admission:
    def __init__(self):
        self.problems = {c: [] for c in CHECKS}
        self.ran = set()
        self.manifest = None
        self.code = None
        self.requirements = None
        self.requirements_raw = None
        self.sut_release = None
        self.validator_output = ""

    def fail(self, check, text):
        self.ran.add(check)
        self.problems[check].append(text)

    def ok(self, check):
        self.ran.add(check)

    @property
    def reasons(self):
        return [t for c in CHECKS for t in self.problems[c]]

    @property
    def accepted(self):
        return not self.reasons

    def checks(self):
        """[{check, passed, detail}] for every check that was evaluated."""
        out = []
        for c in CHECKS:
            if c in self.ran:
                d = {"check": c, "passed": not self.problems[c]}
                if self.problems[c]:
                    d["detail"] = "; ".join(self.problems[c])[:2000]
                out.append(d)
        return out

    def to_doc(self, code_path, manifest_path, cfg):
        return {
            "schema_version": "1.0",
            "admission": "ACCEPTED" if self.accepted else "REJECTED",
            "reasons": self.reasons,
            "checks": self.checks(),
            "submission_id": (self.manifest or {}).get("submission_id"),
            "original_filename": os.path.basename(code_path),
            "manifest_filename": os.path.basename(manifest_path),
            "code_sha256": archive.sha256_bytes(self.code) if self.code is not None else None,
            "contract_sha256": archive.sha256_file(cfg["contract_path"]),
            "requirements_set_version": (self.requirements or {}).get("requirements_set_version"),
            "sut": (self.manifest or {}).get("sut"),
            "validator_output": self.validator_output,
            "checked_at": archive.now_iso(),
        }


def admit(code_path, cfg, manifest_path=None):
    a = Admission()
    manifest_path = manifest_path or manifest_path_for(code_path)
    fname = os.path.basename(code_path)

    try:
        with open(code_path, "rb") as f:
            a.code = f.read()
    except OSError as e:
        a.fail("manifest_schema", "cannot read test file: %s" % e)
        return a
    try:
        with open(manifest_path, encoding="utf-8") as f:
            a.manifest = translate_legacy_names(json.load(f))
    except (OSError, ValueError) as e:
        a.fail("manifest_schema", "cannot read manifest %s: %s" % (os.path.basename(manifest_path), e))
        return a

    errs = schema_errors(cfg, "manifest", a.manifest)
    for e in errs:
        a.fail("manifest_schema", "manifest schema: " + e)
    if errs:
        return a
    a.ok("manifest_schema")
    man = a.manifest

    # 1. hash
    actual = archive.sha256_bytes(a.code)
    if man["code_sha256"] != actual:
        a.fail("code_sha256", "code_sha256 mismatch: manifest %s, file %s" % (man["code_sha256"], actual))
    a.ok("code_sha256")

    # 2. AST <-> manifest
    a.ok("ast")
    a.ok("safety")
    try:
        tree = ast.parse(a.code.decode("utf-8"), filename=fname)
    except (SyntaxError, UnicodeDecodeError) as e:
        a.fail("ast", "code does not parse: %s" % e)
        tree = None
    m_funcs = [t["function"] for t in man["tests"]]
    m_tcs = [t["test_case_id"] for t in man["tests"]]
    for n in sorted({f for f in m_funcs if m_funcs.count(f) > 1}):
        a.fail("ast", "duplicate function in manifest: %s" % n)
    for n in sorted({t for t in m_tcs if m_tcs.count(t) > 1}):
        a.fail("ast", "duplicate test_case_id in manifest: %s" % n)
    allowed = cfg.get("allowed_test_case_prefixes")
    if allowed:
        for tc in m_tcs:
            if tc.split("_")[0] not in allowed:
                a.fail("ast", "test_case_id %s: prefix %s is not an approved prefix (%s; IFARLAB decision 2026-11-25)"
                       % (tc, tc.split("_")[0], ", ".join(allowed)))
    for t in man["tests"]:
        prefix = "test_%s_" % t["test_case_id"].lower()
        if not t["function"].startswith(prefix) or len(t["function"]) == len(prefix):
            a.fail("ast", "function %s does not follow %s<short_name> for %s" % (t["function"], prefix, t["test_case_id"]))
    if tree is not None:
        c_funcs, c_dups = code_tests(tree)
        for n in c_dups:
            a.fail("ast", "duplicate test function in code: %s" % n)
        for n in m_funcs:
            if n not in c_funcs:
                a.fail("ast", "manifest test %s not in code" % n)
        for n in c_funcs:
            if n not in m_funcs:
                a.fail("ast", "code test %s not in manifest" % n)
        for u in unsafe_constructs(tree):
            a.fail("safety", "unsafe construct: " + u)

    # 3. file name
    a.ok("file_name")
    mm = NAME_RE.match(fname)
    if not mm:
        a.fail("file_name", "file name %s is not <submission_id>__<test_case_id>[+N]__<short_name>.py" % fname)
    else:
        sid, first, more, short = mm.group(1), mm.group(2), int(mm.group(3) or 0), mm.group(4)
        if sid != man["submission_id"]:
            a.fail("file_name", "file name submission_id %s != manifest %s" % (sid, man["submission_id"]))
        if first != m_tcs[0]:
            a.fail("file_name", "file name test_case_id %s != first manifest test case %s" % (first, m_tcs[0]))
        if more != len(m_tcs) - 1:
            a.fail("file_name", "file name says %d more test case(s), manifest has %d" % (more, len(m_tcs) - 1))
        exp_short = m_funcs[0][len("test_%s_" % m_tcs[0].lower()):]
        if short != exp_short:
            a.fail("file_name", "file name short name %s != %s (from %s)" % (short, exp_short, m_funcs[0]))
        if manifest_path != manifest_path_for(code_path):
            a.fail("file_name", "manifest is not named %s" % os.path.basename(manifest_path_for(code_path)))

    # 4. requirements + contract (TRC-03: every test case linked to a QCR)
    a.ok("requirements")
    try:
        with open(cfg["requirements_path"], "rb") as f:
            a.requirements_raw = f.read()
        a.requirements = json.loads(a.requirements_raw.decode("utf-8"))
    except (OSError, ValueError) as e:
        a.fail("requirements", "current requirements.json unavailable (%s): %s" % (cfg["requirements_path"], e))
    req_ok = False
    if a.requirements is not None:
        rerrs = schema_errors(cfg, "requirements", a.requirements)
        for e in rerrs:
            a.fail("requirements", "requirements.json schema: " + e)
        # design section 3 (2026-11-24): every QCR a test case is linked to carries priority
        # mandatory | desired; there is no default. Named per test case, even when the schema
        # check above already failed, so the reason says which link is affected.
        by_id = {r.get("id"): r for r in a.requirements.get("requirements", []) if isinstance(r, dict)}
        for t in man["tests"]:
            for rid in t.get("requirements", []):
                r = by_id.get(rid)
                if r is not None and r.get("priority") not in ve.PRIORITIES:
                    a.fail("requirements", "%s: linked %s has %s (mandatory | desired required, no default)"
                           % (t["test_case_id"], rid, "no priority" if "priority" not in r
                              else "priority %r" % r["priority"]))
        if not rerrs:
            req_ok = True
            for p in ve.acceptance_problems(a.requirements):
                a.fail("requirements", "requirements.json: " + p)
            ids = {r["id"] for r in a.requirements["requirements"]}
            for t in man["tests"]:
                if not t["requirements"]:
                    a.fail("requirements", "%s is linked to no requirement" % t["test_case_id"])
                for rid in t["requirements"]:
                    if rid not in ids:
                        a.fail("requirements", "%s: unknown requirement %s" % (t["test_case_id"], rid))
            if man["requirements_set_version"] != a.requirements["requirements_set_version"]:
                a.fail("requirements", "requirements_set_version %s != current %s"
                       % (man["requirements_set_version"], a.requirements["requirements_set_version"]))
    contract = archive.sha256_file(cfg["contract_path"])
    if man["contract_sha256"] != contract:
        a.fail("requirements", "contract_sha256 %s != current robot_capabilities.json %s"
               % (man["contract_sha256"], contract))

    # 5. oracle == requirement (decision 20)
    if req_ok:
        a.ok("oracle")
        for p in ve.oracle_mismatches(a.requirements, man):
            a.fail("oracle", "oracle differs from requirements.json: " + p)

    # 6. SUT registered, same sha256
    a.ok("sut")
    for p in sut_mod.check_reference(cfg, man["sut"]):
        a.fail("sut", p)
    if not a.problems["sut"]:
        a.sut_release = sut_mod.get(cfg, man["sut"]["sut_id"], man["sut"]["version"])

    # 7. scenarios
    a.ok("scenario")
    scen = sorted({t["scenario_id"] for t in man["tests"] if t.get("scenario_id")})
    if scen:
        cat = load_catalog(cfg)
        known = {s["scenario_id"] for s in (cat or {}).get("scenarios", [])}
        for sc in scen:
            if sc not in known:
                a.fail("scenario", "scenario %s not in the scenario catalog%s"
                       % (sc, "" if cat else " (no catalog at %s)" % cfg.get("scenario_catalog_path")))

    # 8. validator, here as well
    ok, out = run_validator(cfg, code_path)
    a.validator_output = out
    a.ok("validator")
    if not ok:
        a.fail("validator", "validate_generated.py failed: " +
               ("; ".join(l for l in out.splitlines() if l.startswith("ERROR")) or out)[:2000])
    return a


def is_legacy_name(path):
    return bool(LEGACY_RE.match(os.path.basename(path)))
