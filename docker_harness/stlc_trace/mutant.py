"""Mutant SUT versions (design decision 25; task doc K4, sections 2.4 / 2.5).

STLC Manager (ASRLab) generates and selects mutants and records the selection and its
seed; IFARLAB registers each mutant as its own SUT version, builds it into its own install
dir and runs only the requested test cases. Mutant runs never enter a requirement
decision, a regression or the regression list, rc-check or a coverage ratio (the verdict
engine skips runs that carry mutant_id). The mutation score is ASRLab's; IFARLAB returns
one mutant_result.json per mutant.

    python3 -m stlc_trace mutant-request REQUEST.json [--jobs N]   register, build, queue the runs
    python3 -m stlc_trace mutant-result M-YYYY-NNNN               mutant_result.json + package
    python3 -m stlc_trace mutant-clean M-YYYY-NNNN                delete the mutant's install dir

Store (records_root/mutants/<mutant_id>/, write-once):
    request.json         the request as received (its sha256 = request_sha256)
    mutation.diff        diff.text, sha256 checked against diff.sha256
    mutant_result.json   the outcome, written once all runs are decided
    <mutant_id>__MUTANT.result.tar + delivery.json   same SSH path as result packages
The mutant SUT version itself lives in the ordinary SUT store:
    sut_root/<sut_id>/<base>-mut.NNNN/  sut_release.json (kind mutant) + source archive
                                         + install/ (deleted by mutant-clean; archive, diff and
                                           hashes are kept)
Its twin_config record is TWIN-<base>-mut.NNNN (the mutated files are part of it).
"""
import json
import os
import shutil
import subprocess
import tarfile
import tempfile

from . import archive
from . import jobs
from . import sut as sut_mod
from . import verdict_engine as ve

PACKAGE_SUFFIX = "__MUTANT.result.tar"


class MutantError(Exception):
    pass


def root(cfg):
    from . import records
    return os.path.join(records.root(cfg), "mutants")


def folder(cfg, mutant_id):
    return os.path.join(root(cfg), mutant_id)


def mutant_version(base_version, mutant_id):
    return "%s-mut.%s" % (base_version, mutant_id.rsplit("-", 1)[1])


def _read(path):
    with open(path, "rb") as f:
        raw = f.read()
    return json.loads(raw.decode("utf-8")), raw


# --------------------------------------------------------------------------- source

def build_source(cfg, base_doc, diff_text, out_dir, version):
    """Extract the base archive, apply the diff (patch -p1, refused if anything does not
    apply cleanly), repack deterministically. Returns the archive path."""
    base_dir = sut_mod.version_dir(cfg, base_doc["sut_id"], base_doc["version"])
    arch = os.path.join(base_dir, base_doc.get("source_archive") or "%s-%s.src.tar.gz" % (base_doc["sut_id"],
                                                                                          base_doc["version"]))
    if archive.sha256_file(arch) != base_doc["source_sha256"]:
        raise MutantError("base source archive sha256 differs from the registered source_sha256")
    tmp = tempfile.mkdtemp(prefix="stlc_mut_")
    try:
        src = os.path.join(tmp, "src")
        os.makedirs(src)
        with tarfile.open(arch, "r:gz") as tar:
            for m in tar.getmembers():
                if m.name.startswith("/") or ".." in m.name.split("/") or not (m.isreg() or m.isdir() or m.issym()):
                    raise MutantError("unsafe member in base archive: %s" % m.name)
            tar.extractall(src)
        dp = os.path.join(tmp, "mutation.diff")
        with open(dp, "w", encoding="utf-8") as f:
            f.write(diff_text)
        for dry in (True, False):
            cmd = ["patch", "-p1", "--batch", "--forward", "--no-backup-if-mismatch", "-r", "-", "-i", dp, "-d", src]
            if dry:
                cmd.insert(1, "--dry-run")
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if r.returncode != 0:
                raise MutantError("diff does not apply to %s %s: %s" % (base_doc["sut_id"], base_doc["version"],
                                                                         r.stdout.decode(errors="replace")[-800:]))
        os.makedirs(out_dir, exist_ok=True)
        name = "%s-%s.src.tar.gz" % (base_doc["sut_id"], version)
        path = os.path.join(out_dir, name)
        import gzip
        trees = [(pkg, os.path.join(src, pkg)) for pkg in sorted(os.listdir(src))]
        with open(path + ".part", "wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6) as gz:
                sut_mod.write_tree_tar(gz, trees, set(cfg["sut"]["exclude_dirs"]))
        os.replace(path + ".part", path)
        pkgs = []
        roles = {p["name"]: p for p in base_doc.get("packages", [])}
        for pkg, d in trees:
            pkgs.append({"name": pkg, "role": "sut", "language": (roles.get(pkg) or {}).get("language") or
                         sut_mod._language(d), "sha256": sut_mod.tree_sha256(d, set(cfg["sut"]["exclude_dirs"]))})
        pkgs += [p for p in base_doc.get("packages", []) if p["role"] == "pinned_dependency"]
        return path, pkgs
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------- request

def request(cfg, request_path, jobs_n=None, install=True, image=None):
    """Takes a mutant_request.json: validates it, registers and builds the mutant SUT
    version, writes its twin_config and queues ONLY the requested test cases.
    Returns {mutant_id, sut, runs: [(test_case_id, run_id or None, note)]}."""
    from .admission import schema_errors
    from . import regression, sut_install, twin_config as tcfg
    req, raw = _read(request_path)
    errs = schema_errors(cfg, "mutant_request", req)
    if errs:
        raise MutantError("mutant_request.json schema: " + "; ".join(errs))
    mid = req["mutant_id"]
    if archive.sha256_bytes(req["diff"]["text"].encode("utf-8")) != req["diff"]["sha256"]:
        raise MutantError("%s: diff.sha256 does not match diff.text" % mid)
    b = req["base_version"]
    base = sut_mod.get(cfg, b["sut_id"], b["version"])
    if base is None:
        raise MutantError("%s: base SUT %s %s is not registered" % (mid, b["sut_id"], b["version"]))
    if base["source_sha256"] != b["source_sha256"]:
        raise MutantError("%s: base source_sha256 differs from the registered %s %s" % (mid, b["sut_id"], b["version"]))
    if (base.get("kind") or "release") != "release":
        raise MutantError("%s: the base of a mutant must be a release" % mid)
    d = folder(cfg, mid)
    if os.path.exists(os.path.join(d, "request.json")):
        with open(os.path.join(d, "request.json"), "rb") as f:
            if f.read() != raw:
                raise MutantError("%s already requested with another request.json (a mutant never changes)" % mid)
    os.makedirs(d, exist_ok=True)
    if not os.path.exists(os.path.join(d, "request.json")):
        archive.write_once(os.path.join(d, "request.json"), raw)
        archive.write_once(os.path.join(d, "mutation.diff"), req["diff"]["text"].encode("utf-8"))
    version = mutant_version(b["version"], mid)
    ref = {"sut_id": b["sut_id"], "version": version}
    if sut_mod.get(cfg, b["sut_id"], version) is None:
        out = os.path.join(d, "release")
        path, pkgs = build_source(cfg, base, req["diff"]["text"], out, version)
        doc = {"schema_version": "1.0", "sut_id": b["sut_id"], "version": version, "kind": "mutant",
               "commit": None, "source_sha256": archive.sha256_file(path), "source_archive": os.path.basename(path),
               "requirements_set_version": base["requirements_set_version"],
               "build": {"image": None, "image_digest": None}, "previous_version": None, "fixes": [],
               "base_version": b["version"], "mutant_id": mid, "mutation_type": req["mutation_type"],
               "mutation": {"diff_sha256": req["diff"]["sha256"], "request_sha256": archive.sha256_bytes(raw),
                            "description": req.get("description") or ""},
               "packages": pkgs, "released_at": archive.now_iso()}
        if doc["source_sha256"] == base["source_sha256"]:
            raise MutantError("%s: the diff changes nothing in the source archive" % mid)
        rp = os.path.join(out, "sut_release.json")
        with open(rp, "w", encoding="utf-8") as f:
            f.write(archive.dumps(doc))
        sut_mod.register(cfg, rp, path)
    reg = sut_mod.get(cfg, b["sut_id"], version)
    ref["source_sha256"] = reg["source_sha256"]
    result = {"mutant_id": mid, "sut": ref, "runs": []}
    if not install:
        return result
    meta = sut_install.install(cfg, b["sut_id"], version, jobs=jobs_n)
    tc_version = "TWIN-%s" % version
    if tcfg.get(cfg, tc_version) is None:
        tcfg.build(cfg, tc_version, meta["install"], image or os.environ.get("HARNESS_IMAGE", "ros2-exec-harness:0.3.2"),
                   ref, ["mutant %s of %s (%s): its own twin_config, never used for a release decision"
                         % (mid, b["version"], req["mutation_type"])])
    # the runs: the latest admitted code of each requested test case, only that test function
    latest = regression.suite(cfg)
    with open(cfg["requirements_path"], "rb") as f:
        req_raw = f.read()
    cur_set = json.loads(req_raw.decode("utf-8"))["requirements_set_version"]
    contract = archive.sha256_file(cfg["contract_path"])
    queued = {j.get("test_case_id") for j in _jobs_of(cfg, mid)}
    for tc in req["test_case_ids"]:
        if tc in queued:
            result["runs"].append((tc, None, "already queued for %s" % mid))
            continue
        if tc not in latest:
            result["runs"].append((tc, None, "no admitted run of %s to re-use" % tc))
            continue
        old, _v = latest[tc]
        man = old.read_json("manifest.json")
        job_old = old.read_json("job.json")
        if man["requirements_set_version"] != cur_set or man["contract_sha256"] != contract:
            result["runs"].append((tc, None, "latest code of %s was admitted under another QCR set or contract" % tc))
            continue
        run_id = archive.allocate_run_id(cfg["runs_root"])
        rf = archive.RunFolder(cfg["runs_root"], run_id)
        with open(old.p("code.py"), "rb") as f:
            rf.write_bytes("code.py", f.read())
        rf.write_json("manifest.json", dict(man, sut=ref))
        rf.write_bytes("requirements.json", req_raw)
        rf.write_json("admission.json", {
            "schema_version": "1.0", "admission": "ACCEPTED", "manifest": True, "reasons": [],
            "origin": "mutant_request", "mutant_id": mid, "submission_id": man["submission_id"],
            "original_filename": man.get("original_filename"),
            "note": "decision 25: %s re-run on mutant %s (%s); code and manifest admitted with %s"
                    % (tc, version, req["mutation_type"], man["submission_id"]),
            "checked_at": archive.now_iso()})
        rf.write_json("job.json", {"schema_version": "1.0", "run_id": run_id, "submission_id": man["submission_id"],
                                   "test_case_id": tc, "function": job_old["function"], "sut": ref,
                                   "mutant_id": mid, "origin": "mutant_request", "mutant_of": old.run_id,
                                   "created_at": archive.now_iso()})
        jobs.enqueue(cfg, {"run_id": run_id, "submission_id": man["submission_id"], "test_case_id": tc,
                           "function": job_old["function"], "sut_id": ref["sut_id"], "sut_version": version,
                           "code_path": rf.p("code.py")})
        with open(os.path.join(d, "runs.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"run_id": run_id, "test_case_id": tc, "mutant_of": old.run_id,
                                "at": archive.now_iso()}, sort_keys=True) + "\n")
        result["runs"].append((tc, run_id, "queued on %s (code of %s)" % (version, old.run_id)))
    return result


def _jobs_of(cfg, mid):
    p = os.path.join(folder(cfg, mid), "runs.jsonl")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


# --------------------------------------------------------------------------- result

def outcome(cfg, mid):
    """(doc, done): the mutant_result document from the runs so far; done = every run decided."""
    d = folder(cfg, mid)
    req, raw = _read(os.path.join(d, "request.json"))
    version = mutant_version(req["base_version"]["version"], mid)
    reg = sut_mod.get(cfg, req["base_version"]["sut_id"], version)
    runs, verdicts, done = [], [], True
    for e in _jobs_of(cfg, mid):
        rf = archive.RunFolder(cfg["runs_root"], e["run_id"])
        v = rf.read_json("verdict.json") if rf.exists("verdict.json") else None
        if v is None:
            done = False
            runs.append({"run_id": e["run_id"], "test_case_id": e["test_case_id"], "verdict": None,
                         "fail_cause": None, "reason": "not finished"})
            continue
        verdicts.append(v)
        runs.append({"run_id": e["run_id"], "test_case_id": e["test_case_id"], "verdict": v["verdict"],
                     "fail_cause": v.get("fail_cause"), "reason": v.get("reason", "")})
    queued = {e["test_case_id"] for e in _jobs_of(cfg, mid)}
    not_run = [{"test_case_id": tc, "reason": "not queued (see mutant-request output)"}
               for tc in req["test_case_ids"] if tc not in queued]
    res, killers = ve.mutant_outcome(verdicts)
    if not verdicts:
        res = "inconclusive"
    doc = {"schema_version": "1.0", "mutant_id": mid,
           "sut": {"sut_id": req["base_version"]["sut_id"], "version": version,
                   "source_sha256": reg["source_sha256"] if reg else req["base_version"]["source_sha256"]},
           "base_version": req["base_version"]["version"], "request_sha256": archive.sha256_bytes(raw),
           "outcome": res, "killed_by": killers, "run_ids": [r["run_id"] for r in runs], "runs": runs,
           "not_run": not_run, "decided_at": archive.now_iso(), "engine_version": ve.ENGINE_VERSION}
    return doc, done


def finish(cfg, mid):
    """Writes mutant_result.json (once, when every run is decided), the package
    <mutant_id>__MUTANT.result.tar into the folder and the outbox, and indexes it."""
    from . import delivery, index
    d = folder(cfg, mid)
    p = os.path.join(d, "mutant_result.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    doc, done = outcome(cfg, mid)
    if not done:
        raise MutantError("%s: runs not finished yet: %s" % (mid, ", ".join(r["run_id"] for r in doc["runs"]
                                                                            if r["verdict"] is None)))
    from .admission import schema_errors
    errs = schema_errors(cfg, "mutant_result", doc)
    if errs:
        raise MutantError("mutant_result.json schema: " + "; ".join(errs))
    data = archive.dumps(doc).encode("utf-8")
    archive.write_once(p, data)
    name = mid + PACKAGE_SUFFIX
    pkg = os.path.join(d, name)
    archive.write_once(pkg, delivery._tar_bytes([("mutant_result.json", data)]))
    delivery._to_outbox(cfg, pkg, name, mid)
    u = delivery.Unit.for_mutant(cfg, mid)
    u.set({"schema_version": "1.0", "run_id": None, "submission_id": None, "package": name,
           "package_sha256": archive.sha256_file(pkg), "status": "pending", "attempts": 0,
           "target": None, "error": None, "note": None})
    index.add_mutant(cfg, dict(doc, mutation_type=_mutation_type(cfg, mid)))
    delivery.spawn_worker(cfg, mid)
    return doc


def results(cfg):
    """Every mutant_result.json, with mutation_type from its request (for the index)."""
    out = []
    r = root(cfg)
    for mid in sorted(os.listdir(r)) if os.path.isdir(r) else []:
        p = os.path.join(r, mid, "mutant_result.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
            out.append(dict(doc, mutation_type=_mutation_type(cfg, mid)))
    return out


def _mutation_type(cfg, mid):
    try:
        return _read(os.path.join(folder(cfg, mid), "request.json"))[0].get("mutation_type")
    except (OSError, ValueError):
        return None


# --------------------------------------------------------------------------- disk

def clean(cfg, mid, twin_states=None):
    """Deletes the mutant's build products (src/, build/, install/, ~865 MB) -- ONLY for a
    SUT version this module registered (kind mutant, the same mutant_id) and only when no
    running twin uses it. The source archive, sut_release.json, install.json (hashes), the
    request and the diff stay. Returns the removed paths."""
    from . import runenv, sut_install
    d = folder(cfg, mid)
    if not os.path.exists(os.path.join(d, "request.json")):
        raise MutantError("%s: no mutant request at IFARLAB" % mid)
    req, _raw = _read(os.path.join(d, "request.json"))
    sid, version = req["base_version"]["sut_id"], mutant_version(req["base_version"]["version"], mid)
    reg = sut_mod.get(cfg, sid, version)
    if reg is None or reg.get("kind") != "mutant" or reg.get("mutant_id") != mid:
        raise MutantError("%s %s is not a mutant registered for %s: refused" % (sid, version, mid))
    states = twin_states
    if states is None:
        states = []
        sdir = os.path.dirname(runenv.state_path(0))
        for n in sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []:
            if n.startswith("twin") and n.endswith(".json"):
                st = runenv.twin_state(int(n[4:-5]))
                if st:
                    states.append(st)
    busy = [st for st in states if st.get("sut_version") == version]
    if busy:
        raise MutantError("%s is still loaded by twin(s) %s: stop or switch them first"
                          % (version, ", ".join(str(st.get("twin")) for st in busy)))
    p = sut_install.paths(cfg, sid, version)
    removed = []
    for k in ("install", "build", "src"):
        if os.path.exists(p[k]):
            subprocess.run(["chmod", "-R", "u+w", p[k]], check=False)
            shutil.rmtree(p[k])
            removed.append(p[k])
    with open(os.path.join(d, "clean.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"removed": removed, "at": archive.now_iso()}) + "\n")
    return removed
