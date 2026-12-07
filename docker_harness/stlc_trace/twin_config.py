"""twin_config: the versioned twin configuration (decision 15, TWN-01, task doc Gorev 4).

A twin_config record (TWIN-x.y.z) lists, with sha256 of the CONTENT (symlinks followed:
the workspace install is a symlink install into src/):
  - key files with a role: world (ifarlab.sdf: camera, lights, physics), URDF/xacro,
    SRDF, MoveIt config, controller params (use_sim_time, gz_ros2_control), Gazebo
    bridge, the twin launch file, fixture/part models (conveyor, cube);
  - every SUT package's installed share tree (any other change is caught too);
  - robot_capabilities.json (contract);
  - the harness image digest;
  - pinned dependencies (source tree hash);
  - notes: known differences to the real cell (2026-11-23: recorded only).
twin_config_sha256 = sha256 of the lines '<sha256>  <path>\\n' sorted by path, then
'<image digest>  harness_image\\n' (contracts/schemas/twin_config.schema.json).

Records are write-once: twin_config_root/<TWIN-x.y.z>.json. current.json maps a SUT
version to its twin_config version (all twins running that SUT version use it). A
listed file that changes without a new version stops runs on that SUT version
(verify() -> the run is INCONCLUSIVE, infrastructure).
"""
import hashlib
import json
import os
import re
import subprocess

from . import archive

VERSION_RE = re.compile(r"^TWIN-(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-mut\.\d{4})?$")  # -mut.NNNN: a mutant SUT version (K4)

# Hash rules (2026-11-23 decision). A record keeps the rule it was made with ("hash_rule";
# absent = "1") and is always verified with that rule; no record is ever rewritten.
#   "1": every file of a package's installed share tree.
#   "2": the same without colcon/ament-generated environment scripts (setup.*, local_setup.*,
#        package.{sh,bash,zsh,ps1,dsv}, hook/, environment/): they contain the install path, so
#        the same sources in two install dirs gave two twin_config_sha256 values.
CURRENT_HASH_RULE = "2"
GENERATED_RE = re.compile(r"^(local_)?setup\.(sh|bash|zsh|ps1|dsv)$|^package\.(sh|bash|zsh|ps1|dsv)$")
GENERATED_DIRS = ("hook", "environment")

# (package, path inside share/<package>, role)
KEY_FILES = [
    ("mobile_manipulator_description", "worlds/ifarlab.sdf", "world"),
    ("my_robot_cell_control", "launch/ifarlab_digital_twin.launch.py", "launch"),
    ("my_robot_cell_control", "urdf/whole_cell_sim.urdf.xacro", "urdf"),
    ("my_robot_cell_control", "config/whole_cell_sim_controllers.yaml", "controllers"),
    ("my_robot_cell_gz", "bridge/bridgos.yaml", "bridge"),
    ("sim_ifarlab_moveit_config", "config/whole_cell_sim.srdf", "srdf"),
    ("sim_ifarlab_moveit_config", "config/joint_limits.yaml", "moveit"),
    ("sim_ifarlab_moveit_config", "config/kinematics.yaml", "moveit"),
    ("sim_ifarlab_moveit_config", "config/ompl_planning.yaml", "moveit"),
    ("sim_ifarlab_moveit_config", "config/moveit_controllers.yaml", "moveit"),
    ("sim_ifarlab_moveit_config", "config/pilz_cartesian_limits.yaml", "moveit"),
    ("mobile_manipulator_description", "urdf/ifarlab_environment.xacro", "fixture"),
    ("conveyorbelt_gz", "sdf/conveyor.sdf", "fixture"),
    ("conveyorbelt_gz", "sdf/RedCube.sdf", "model"),
]
NOTES = [
    "Twin MoveIt config is sim_ifarlab_moveit_config; the real cell runs real_ifarlab_moveit_config. "
    "Known differences (recorded only, 2026-11-23): OMPL request_adapters (FixStartStateBounds, "
    "FixStartStateCollision, FixWorkspaceBounds only on the real side) and moveit_controllers.yaml.",
    "Twin URDF is whole_cell_sim.urdf.xacro; the real cell uses whole_cell_real.urdf.xacro.",
    "Seeds: the twin launch does not pass a Gazebo seed (gz sim --seed exists, the SUT launch does not "
    "expose it); MoveIt 2.5.9 does not expose the OMPL seed.",
]


class TwinConfigError(Exception):
    pass


def root(cfg):
    return cfg.get("twin_config_root") or os.path.join(os.path.dirname(cfg["runs_root"]), "twin_config")


def content_tree_sha256(d, rule="1"):
    """sha256 over '<content sha256>  <relative path>' of every file (symlinks followed);
    rule "2" leaves out the generated environment scripts."""
    lines = []
    for dp, dns, fns in os.walk(d, followlinks=True):
        dns[:] = sorted(x for x in dns if x != "__pycache__"
                        and not (rule != "1" and dp == d and x in GENERATED_DIRS))
        for f in sorted(fns):
            if f.endswith((".pyc", ".pyo")):
                continue
            if rule != "1" and dp == d and GENERATED_RE.match(f):
                continue
            p = os.path.join(dp, f)
            if os.path.isfile(p):
                lines.append("%s  %s\n" % (archive.sha256_file_cached(p), os.path.relpath(p, d)))
    archive.flush_hash_cache()
    lines.sort(key=lambda l: l.split("  ", 1)[1])
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def share(install_root, pkg):
    return os.path.join(install_root, pkg, "share", pkg)


def image_digest(image):
    try:
        out = subprocess.run(["docker", "image", "inspect", "-f", "{{.Id}}", image],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20)
        return out.stdout.decode().strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def collect(cfg, install_root, image, image_digest_value=None, rule=CURRENT_HASH_RULE):
    """files[] and harness_image of the configuration a twin on install_root would load."""
    files = []
    for pkg, rel, role in KEY_FILES:
        p = os.path.join(share(install_root, pkg), rel)
        if not os.path.isfile(p):
            raise TwinConfigError("key file missing: %s" % p)
        files.append({"path": "%s/%s" % (pkg, rel), "package": pkg, "role": role, "sha256": archive.sha256_file(p)})
    for pkg in sorted(cfg["sut"]["packages"]):
        d = share(install_root, pkg)
        if not os.path.isdir(d):
            raise TwinConfigError("SUT package not installed: %s" % d)
        files.append({"path": "%s/" % pkg, "package": pkg, "role": "other", "sha256": content_tree_sha256(d, rule)})
    files.append({"path": "docker_harness/robot_capabilities.json", "role": "contract",
                  "sha256": archive.sha256_file(cfg["contract_path"])})
    files.sort(key=lambda f: f["path"])
    digest = image_digest_value if image_digest_value is not None else image_digest(image)
    return files, {"tag": image, "digest": digest}


def config_sha256(files, digest):
    text = "".join("%s  %s\n" % (f["sha256"], f["path"]) for f in sorted(files, key=lambda f: f["path"]))
    text += "%s  harness_image\n" % (digest or "none")
    return hashlib.sha256(text.encode()).hexdigest()


def pinned(cfg):
    from . import sut as sut_mod
    out = []
    for name, rel in sorted(cfg["sut"]["pinned_dependencies"].items()):
        out.append({"name": name, "version": None,
                    "sha256": sut_mod.tree_sha256(os.path.join(cfg["src_root"], rel), set(cfg["sut"]["exclude_dirs"]))})
    return out


def path_of(cfg, version):
    return os.path.join(root(cfg), version + ".json")


def get(cfg, version):
    p = path_of(cfg, version)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def current_map(cfg):
    p = os.path.join(root(cfg), "current.json")
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def current_for(cfg, sut_ref):
    """The twin_config record in force for a SUT version (None if none)."""
    key = "%s %s" % (sut_ref["sut_id"], sut_ref["version"]) if sut_ref else "workspace"
    v = current_map(cfg).get(key)
    return get(cfg, v) if v else None


def build(cfg, version, install_root, image, sut_ref=None, notes=None, image_digest_value=None):
    """Writes a new write-once twin_config record and makes it current for sut_ref."""
    if not VERSION_RE.match(version):
        raise TwinConfigError("version %r is not TWIN-x.y.z" % version)
    if get(cfg, version) is not None:
        raise TwinConfigError("%s exists; a twin_config version never changes" % version)
    files, img = collect(cfg, install_root, image, image_digest_value, CURRENT_HASH_RULE)
    doc = {"schema_version": "1.0", "twin_config_version": version, "hash_rule": CURRENT_HASH_RULE,
           "twin_config_sha256": config_sha256(files, img["digest"]), "created_at": archive.now_iso(),
           "sut": dict(sut_ref) if sut_ref else None, "install_root": install_root,
           "files": files, "harness_image": img, "pinned_dependencies": pinned(cfg),
           "notes": list(NOTES) + list(notes or [])}
    from .admission import schema_errors
    errs = schema_errors(cfg, "twin_config", doc)
    if errs:
        raise TwinConfigError("schema: " + "; ".join(errs))
    os.makedirs(root(cfg), exist_ok=True)
    archive.write_once(path_of(cfg, version), archive.dumps(doc).encode())
    set_current(cfg, sut_ref, version)
    return doc


def set_current(cfg, sut_ref, version):
    key = "%s %s" % (sut_ref["sut_id"], sut_ref["version"]) if sut_ref else "workspace"
    m = current_map(cfg)
    m[key] = version
    os.makedirs(root(cfg), exist_ok=True)
    with open(os.path.join(root(cfg), "current.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"sut": key, "twin_config_version": version, "at": archive.now_iso()}) + "\n")
    archive.replace_atomic(os.path.join(root(cfg), "current.json"), archive.dumps(m).encode())


def verify(cfg, doc, install_root=None, image_digest_value=None):
    """Problems: listed files that differ from the record ([] = the twin matches it)."""
    install_root = install_root or doc.get("install_root")
    try:
        files, img = collect(cfg, install_root, doc["harness_image"]["tag"], image_digest_value,
                             doc.get("hash_rule", "1"))
    except TwinConfigError as e:
        return [str(e)]
    want = {f["path"]: f["sha256"] for f in doc["files"]}
    have = {f["path"]: f["sha256"] for f in files}
    probs = ["%s changed" % p for p in sorted(want) if have.get(p) != want[p]]
    probs += ["%s not in %s" % (p, doc["twin_config_version"]) for p in sorted(set(have) - set(want))]
    if img["digest"] != doc["harness_image"]["digest"]:
        probs.append("harness image %s digest %s != %s" % (img["tag"], img["digest"], doc["harness_image"]["digest"]))
    if probs:
        probs.insert(0, "twin configuration differs from %s; release a new twin_config version"
                     % doc["twin_config_version"])
    return probs
