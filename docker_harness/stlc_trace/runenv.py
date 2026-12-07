"""Pre-run check and env.json content of one run (task doc Gorev 4, EXE-02, EXE-03).

preflight(run_id, twin):
  ok      the twin runs the SUT version the run needs, that version's install is
          unchanged since its build, and a twin_config record for that SUT version
          exists and matches what the twin loads (incl. the harness image digest)
  switch  the twin runs another SUT version: the caller restarts it with twin_sut.sh
          (holding the lock) and checks again
  fail    anything else -> the run does not start; it is finalized INCONCLUSIVE
          with fail_cause-free "infrastructure: ..." reasons
The result is kept as RUN_WORK/preflight.json for env.json.

Seeds (Karar 21): the twin launch does not pass a Gazebo seed (gz sim --seed exists,
the SUT launch file does not expose it) and MoveIt 2.5.9 does not expose the OMPL seed,
so both are recorded as null with that note -- not invented.
"""
import json
import os
import subprocess

from . import archive
from . import sut as sut_mod
from . import sut_install
from . import twin_config as tcfg

SEEDS_NOTE = ("not settable: the twin launch does not pass gz sim --seed and MoveIt 2.5.9 does not expose "
              "the OMPL seed; reproducibility is measured instead (NFR-03)")


def state_path(twin):
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "stlc", "twin%d.json" % twin)


def twin_state(twin):
    """What twin N's current process runs (written by twin_start.sh), or None when the
    file is missing or belongs to an earlier start of the unit."""
    try:
        with open(state_path(twin), encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return None
    try:
        inv = subprocess.run(["systemctl", "--user", "show", "-p", "InvocationID", "--value", "twin@%d.service" % twin],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.decode().strip()
    except (OSError, subprocess.TimeoutExpired):
        inv = ""
    if inv and st.get("invocation_id") and inv != st["invocation_id"]:
        return None
    return st


def preflight(cfg, run_id, twin, image, state=None, image_digest_value=None):
    rf = archive.RunFolder(cfg["runs_root"], run_id)
    job = rf.read_json("job.json") if rf.exists("job.json") else {}
    want = job.get("sut")                                   # None: legacy run, any SUT
    st = state if state is not None else twin_state(twin)
    res = {"status": "ok", "problems": [], "twin": twin, "want_sut": want, "twin_state": st,
           "sut": None, "twin_config": None, "install_root": None, "checked_at": archive.now_iso()}
    if st is None:
        res.update(status="fail", problems=["state of twin %d unknown (not started by twins.sh / twin_start.sh?)" % twin])
        return res
    if want and st.get("sut_version") != want["version"]:
        res["status"] = "switch"
        res["problems"] = ["twin %d runs SUT %s, the run needs %s %s"
                           % (twin, st.get("sut_version") or "workspace", want["sut_id"], want["version"])]
        return res
    res["install_root"] = st.get("install_root")
    if st.get("sut_version"):
        ref = {"sut_id": st["sut_id"], "version": st["sut_version"]}
        reg = sut_mod.get(cfg, ref["sut_id"], ref["version"])
        if reg is None:
            res["problems"].append("SUT %s %s is not registered" % (ref["sut_id"], ref["version"]))
        else:
            ref["source_sha256"] = reg["source_sha256"]
            res["sut"] = ref
            res["problems"] += sut_install.verify(cfg, ref["sut_id"], ref["version"])
    tc = tcfg.current_for(cfg, res["sut"])
    if tc is None:
        res["problems"].append("no twin_config for SUT %s (python3 -m stlc_trace twin-config new TWIN-x.y.z --sut %s)"
                               % ((res["sut"] or {}).get("version") or "workspace",
                                  (res["sut"] or {}).get("version") or "workspace"))
    else:
        res["twin_config"] = {"version": tc["twin_config_version"], "sha256": tc["twin_config_sha256"],
                              "harness_image": tc["harness_image"]}
        res["problems"] += tcfg.verify(cfg, tc, st.get("install_root"), image_digest_value)
        if tc["harness_image"]["tag"] != image:
            res["problems"].append("run image %s != twin_config image %s" % (image, tc["harness_image"]["tag"]))
    if res["problems"]:
        res["status"] = "fail"
    return res


def planner_params(install_root):
    """The planner configuration the twin's move_group loads (from its installed files)."""
    out = {}
    if not install_root:
        return out
    share = os.path.join(install_root, "sim_ifarlab_moveit_config", "share", "sim_ifarlab_moveit_config", "config")
    p = os.path.join(share, "ompl_planning.yaml")
    if os.path.exists(p):
        try:
            import yaml
            with open(p, encoding="utf-8") as f:
                doc = yaml.safe_load(f) or {}
            out["ompl_planning_yaml_sha256"] = archive.sha256_file(p)
            out["request_adapters"] = doc.get("request_adapters")
            out["start_state_max_bounds_error"] = doc.get("start_state_max_bounds_error")
            groups = {k: v.get("default_planner_config") or (v.get("planner_configs") or [None])[0]
                      for k, v in doc.items() if isinstance(v, dict) and "planner_configs" in v}
            out["default_planner_by_group"] = dict(sorted(groups.items()))
        except Exception as e:  # noqa: BLE001
            out["error"] = "ompl_planning.yaml unreadable: %s" % e
    return out


def golden_run_for(cfg, twin):
    """TWN-03: the twin's passing golden run of today (run_id in the golden archive), else None."""
    if twin is None:
        return None
    try:
        from . import golden
        st = golden.twin_status(cfg, twin)
    except Exception:  # noqa: BLE001  env.json must still be written
        return None
    if st and st.get("state") == "ok" and st.get("date") == archive.now_iso()[:10]:
        return st.get("golden_run_id")
    return None


def env_fields(cfg, pre, image, image_digest_value):
    """The Gorev 4 fields of env.json from the preflight result."""
    pre = pre or {}
    twin = pre.get("twin")
    st = pre.get("twin_state") or {}
    tc = pre.get("twin_config") or {}
    cat = cfg.get("scenario_catalog_path")
    return {
        "twin": twin, "ros_domain_id": (10 + twin) if twin is not None else None,
        "gz_partition": ("twin%d" % twin) if twin is not None else None,
        "harness_image": {"tag": image, "digest": image_digest_value},
        "sut": pre.get("sut"),
        "twin_config": {"version": tc["version"], "sha256": tc["sha256"]} if tc else None,
        "scenario_catalog_sha256": archive.sha256_file(cat) if cat and os.path.exists(cat) else None,
        "seeds": {"ompl": None, "gazebo": st.get("gz_seed")},
        "seeds_note": SEEDS_NOTE,
        "planner_params": planner_params(pre.get("install_root")),
        "verification_level": "twin",
        "golden_run_id": golden_run_for(cfg, twin),
        "twin_install_root": pre.get("install_root"),
        "preflight": {"status": pre.get("status"), "problems": pre.get("problems", [])},
    }
