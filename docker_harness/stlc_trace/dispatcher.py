"""Run dispatcher: test case runs from the persistent queue onto free twins (task doc Gorev 7).

    python3 -m stlc_trace dispatch          # foreground loop (normally a transient user unit,
                                            # started on demand by run_test.sh: ensure_running)

Every POLL_S seconds:
  1. recover: a 'running' job whose worker process is gone and whose run has no verdict
     is finalized INCONCLUSIVE ("run interrupted"), never re-run (decision 5);
  2. inbox: complete submissions dropped by the restricted account (NAME.ready in
     cfg["submit_inbox"]/incoming) are taken in (admission, split, queue);
  3. assign: oldest pending job -> first healthy twin whose lock is free, up to
     cfg["max_parallel"] (default: number of running twins). The twin lock
     (/run/lock/stlc-twinN.lock) is taken here and handed to the worker
     (twins/run_case.sh RUN_ID N), which holds it for test + reset + archiving.
A twin that crashes only affects its own run (decision 10, NFR-02): run_case.sh
detects it, the run is INCONCLUSIVE, the twin restarts and the other runs go on.
"""
import fcntl
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import time

from . import archive
from . import golden
from . import jobs

HARNESS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN_CASE = os.path.join(HARNESS, "twins", "run_case.sh")
POLL_S = 2.0
_workers = {}      # pid -> Popen, reaped in loop()


def unit_name(cfg):
    return "stlc-dispatcher-%s" % hashlib.sha256(cfg["queue_path"].encode()).hexdigest()[:8]


def _systemctl(*args, timeout=10):
    try:
        return subprocess.run(["systemctl", "--user"] + list(args), stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=timeout).stdout.decode().strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def running_twins():
    out = _systemctl("list-units", "twin@*.service", "--state=active", "--plain", "--no-legend")
    ids = []
    for line in out.splitlines():
        name = line.split()[0] if line.split() else ""
        if name.startswith("twin@") and name.endswith(".service"):
            try:
                ids.append(int(name[5:-8]))
            except ValueError:
                pass
    return sorted(ids)


def healthy(n, min_uptime):
    if _systemctl("is-active", "twin@%d.service" % n) != "active":
        return False
    since = _systemctl("show", "-p", "ActiveEnterTimestampMonotonic", "--value", "twin@%d.service" % n)
    try:
        with open("/proc/uptime") as f:
            now = float(f.read().split()[0])
        return now - int(since) / 1e6 >= min_uptime
    except (ValueError, OSError):
        return False


def lock_path(n):
    return os.path.join(os.environ.get("HARNESS_LOCK_DIR", "/run/lock"), "stlc-twin%d.lock" % n)


def try_lock(n):
    fd = os.open(lock_path(n), os.O_WRONLY | os.O_CREAT, 0o666)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except OSError:
        os.close(fd)
        return None


def alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            return b"run_case.sh" in f.read()
    except OSError:
        return False


def log_dir(cfg):
    d = os.path.join(cfg["runs_root"], ".work", "logs")
    os.makedirs(d, exist_ok=True)
    return d


def recover(cfg, log=print):
    """Finalize runs whose worker died (host or dispatcher restart, kill)."""
    from . import pipeline
    n = 0
    for j in jobs.list_jobs(cfg, ("running",)):
        if alive(j["pid"]):
            continue
        rf = archive.RunFolder(cfg["runs_root"], j["run_id"])
        if rf.exists("verdict.json"):
            v = rf.read_json("verdict.json")
            jobs.finish(cfg, j["run_id"], None, v.get("verdict"), note="finished, queue state repaired")
            continue
        if j["twin"]:
            subprocess.run(["docker", "kill", "stlc-twin%d-%s" % (j["twin"], j["run_id"])],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log("[dispatcher] %s on twin %s was interrupted; recording it INCONCLUSIVE" % (j["run_id"], j["twin"]))
        pipeline.finalize(cfg, j["run_id"], None, j["twin"], None, None, j["started_at"], archive.now_iso(),
                          "manifest" if rf.exists("manifest.json") else "legacy",
                          infra_problems=["run interrupted (worker or host stopped) before it finished"])
        n += 1
    return n


def take_inbox(cfg, log=print):
    """Submissions from the restricted account's inbox (NAME.ready = complete)."""
    from . import submission
    box = cfg.get("submit_inbox")
    if not box:
        return 0
    inc = os.path.join(box, "incoming")
    done_dir = os.path.join(box, "processed")
    if not os.path.isdir(inc):
        return 0
    n = 0
    for ready in sorted(f for f in os.listdir(inc) if f.endswith(".ready")):
        name = ready[:-len(".ready")]
        path = os.path.join(inc, name)
        if not os.path.exists(path):
            continue
        if MUTANT_REQUEST_RE.match(name):            # stlc_submit "mutant ..." (2026-11-25)
            _take_mutant_request(cfg, inc, done_dir, name, ready, log)
            n += 1
            continue
        if not name.endswith(".py"):
            log("[dispatcher] inbox %s: not a submission or mutant request, left alone" % name)
            continue
        res = submission.submit(cfg, path)
        log("[dispatcher] inbox %s -> %s %s" % (name, res["mode"], " ".join(res.get("run_ids", []))))
        stamp = time.strftime("%Y%m%dT%H%M%S")
        os.makedirs(done_dir, exist_ok=True)
        for f in (name, name[:-3] + ".manifest.json", ready):
            src = os.path.join(inc, f)
            if os.path.exists(src):
                shutil.move(src, os.path.join(done_dir, "%s__%s" % (stamp, f)))
        n += 1
    return n


MUTANT_REQUEST_RE = re.compile(r"\AM-[0-9]{4}-[0-9]{4}\.mutant_request\.json\Z")


def _take_mutant_request(cfg, inc, done_dir, name, ready, log):
    """A mutant_request.json from the inbox -> the mutant pipeline (register, build, queue the
    listed test cases). The request is moved to processed/ either way; a refusal is written next
    to it as <stamp>__<name>.refused.txt."""
    from . import mutant
    stamp = time.strftime("%Y%m%dT%H%M%S")
    os.makedirs(done_dir, exist_ok=True)
    note = None
    try:
        res = mutant.request(cfg, os.path.join(inc, name))
        log("[dispatcher] inbox %s -> mutant %s (%s): %s" % (
            name, res["mutant_id"], res["sut"]["version"],
            " ".join("%s=%s" % (tc, rid or "-") for tc, rid, _n in res["runs"])))
    except Exception as e:  # noqa: BLE001  MutantError, SutError, InstallError ...: refused, never retried
        note = "%s refused: %s" % (name, e)
        log("[dispatcher] inbox " + note)
    for f in (name, ready):
        src = os.path.join(inc, f)
        if os.path.exists(src):
            shutil.move(src, os.path.join(done_dir, "%s__%s" % (stamp, f)))
    if note:
        with open(os.path.join(done_dir, "%s__%s.refused.txt" % (stamp, name)), "w", encoding="utf-8") as f:
            f.write(note + "\n")


def finish_mutants(cfg, log=print):
    """Every mutant whose runs are all decided gets its mutant_result.json and
    <mutant_id>__MUTANT.result.tar (delivered like a result package; production root only)."""
    from . import mutant
    root = mutant.root(cfg)
    n = 0
    for mid in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        d = os.path.join(root, mid)
        if os.path.exists(os.path.join(d, "mutant_result.json")) or not os.path.exists(os.path.join(d, "runs.jsonl")):
            continue
        _doc, done = mutant.outcome(cfg, mid)
        if done:
            doc = mutant.finish(cfg, mid)
            log("[dispatcher] mutant %s: %s %s" % (mid, doc["outcome"], " ".join(doc["killed_by"])))
            n += 1
    return n


def assign(cfg, min_uptime, log=print):
    """Start pending jobs on free healthy twins. Returns the number started."""
    pending = jobs.list_jobs(cfg, ("pending",))
    if not pending:
        return 0
    twins = running_twins()
    limit = cfg.get("max_parallel") or len(twins)
    busy = len(jobs.list_jobs(cfg, ("running",)))
    started = 0
    for n in twins:
        if busy >= limit or not pending:
            break
        if not healthy(n, min_uptime):
            continue
        # K7 (TWN-03): a pinned job (golden run) goes only to its twin; a quarantined twin
        # takes no other job until a golden run on it passes again
        job = next((j for j in pending if j.get("pin_twin") == n), None)
        if job is None and not golden.quarantined(cfg, n):
            job = next((j for j in pending if j.get("pin_twin") is None), None)
        if job is None:
            continue
        fd = try_lock(n)
        if fd is None:
            continue
        pending.remove(job)
        if not jobs.claim(cfg, job["run_id"], n):
            os.close(fd)
            continue
        out = open(os.path.join(log_dir(cfg), job["run_id"] + ".out"), "ab")
        env = dict(os.environ)
        try:
            p = subprocess.Popen([RUN_CASE, job["run_id"], str(n)], stdout=out, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, pass_fds=(fd,), start_new_session=True, env=env,
                                 cwd=HARNESS)
        except OSError as e:
            jobs.release(cfg, job["run_id"], note="worker did not start: %s" % e)
            os.close(fd)
            out.close()
            continue
        os.close(fd)            # the worker holds the lock now
        out.close()
        _workers[p.pid] = p
        jobs.set_pid(cfg, job["run_id"], p.pid)
        log("[dispatcher] %s (%s) -> twin %d, worker pid %d" % (job["run_id"], job["test_case_id"] or "legacy", n, p.pid))
        busy += 1
        started += 1
    return started


def loop(cfg, min_uptime=60.0, idle_exit_s=None, log=print):
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    signal.signal(signal.SIGINT, lambda *_: stop.append(1))
    log("[dispatcher] queue %s, runs %s" % (cfg["queue_path"], cfg["runs_root"]))
    recover(cfg, log)
    idle_since = time.time()
    while not stop:
        for pid, p in list(_workers.items()):      # reap finished workers (no zombies)
            if p.poll() is not None:
                del _workers[pid]
        try:
            take_inbox(cfg, log)
            recover(cfg, log)
            assign(cfg, min_uptime, log)
            finish_mutants(cfg, log)
        except Exception as e:  # noqa: BLE001  the dispatcher must keep going
            log("[dispatcher] error: %s" % e)
        if jobs.list_jobs(cfg, ("pending", "running")):
            idle_since = time.time()
        elif idle_exit_s and time.time() - idle_since > idle_exit_s:
            log("[dispatcher] idle for %d s, exiting" % idle_exit_s)
            break
        time.sleep(POLL_S)
    return 0


def ensure_running(cfg):
    """Start the dispatcher as a transient user unit if it is not running (on demand)."""
    unit = unit_name(cfg)
    if _systemctl("is-active", unit + ".service") == "active":
        return unit
    _systemctl("reset-failed", unit + ".service")
    path = cfg.get("_config_path") or os.environ.get("STLC_TRACE_CONFIG")
    env = ["-E", "STLC_TRACE_CONFIG=%s" % path] if path else []
    log = os.path.join(log_dir(cfg), "dispatcher.log")
    subprocess.run(["systemd-run", "--user", "--unit", unit, "--collect", "-p", "WorkingDirectory=%s" % HARNESS,
                    "-p", "StandardOutput=append:%s" % log, "-p", "StandardError=append:%s" % log] + env +
                   ["-E", "HARNESS_MIN_UPTIME=%s" % os.environ.get("HARNESS_MIN_UPTIME", "60"),
                    "-E", "HARNESS_IMAGE=%s" % os.environ.get("HARNESS_IMAGE", "ros2-exec-harness:0.3.2"),
                    sys.executable, "-u", "-m", "stlc_trace", "dispatch", "--idle-exit", "900"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    return unit
