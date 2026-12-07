"""Builds a registered SUT version into its own install dir (task doc Gorev 4).

    sut_root/<sut_id>/<version>/src/       the source archive, extracted after its sha256
                                           was checked again (read-only)
                               /build/     colcon build base
                               /install/   colcon install base (read-only when done)
                               /install.json  {source_sha256, installed_at, packages,
                                               underlay, tree_sha256}

The build overlays the workspace install (~/colcon_ws/install: pinned dependencies and
everything else the SUT packages build against) and never touches it. A twin runs a SUT
version by sourcing that version's install/setup.bash after the workspace (twin_start.sh).
verify() re-hashes the install tree; a run on an install that changed after the build is
refused (the run becomes INCONCLUSIVE, infrastructure).
"""
import json
import os
import shutil
import subprocess
import tarfile

from . import archive
from . import sut as sut_mod

UNDERLAY = os.path.expanduser("~/colcon_ws/install/setup.bash")


class InstallError(Exception):
    pass


def paths(cfg, sut_id, version):
    d = sut_mod.version_dir(cfg, sut_id, version)
    return {"dir": d, "src": os.path.join(d, "src"), "build": os.path.join(d, "build"),
            "install": os.path.join(d, "install"), "meta": os.path.join(d, "install.json"),
            "log": os.path.join(d, "build.log")}


def tree_sha256(root):
    """sha256 over '<sha256>  <relative path>' of every regular file and symlink target, sorted."""
    import hashlib
    lines = []
    for dp, dns, fns in os.walk(root):
        dns.sort()
        for f in sorted(fns):
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, root)
            if os.path.islink(p):
                lines.append("link:%s  %s\n" % (os.readlink(p), rel))
            elif os.path.isfile(p) and not f.endswith((".pyc", ".pyo")) and "__pycache__" not in dp:
                lines.append("%s  %s\n" % (archive.sha256_file_cached(p), rel))
    archive.flush_hash_cache()
    return hashlib.sha256("".join(sorted(lines, key=lambda l: l.split("  ", 1)[1])).encode()).hexdigest()


def installed(cfg, sut_id, version):
    p = paths(cfg, sut_id, version)
    if not os.path.exists(p["meta"]):
        return None
    with open(p["meta"], encoding="utf-8") as f:
        return json.load(f)


def _chmod_ro(root):
    for dp, dns, fns in os.walk(root):
        for n in fns:
            p = os.path.join(dp, n)
            if not os.path.islink(p):
                os.chmod(p, os.stat(p).st_mode & ~0o222)
        os.chmod(dp, os.stat(dp).st_mode & ~0o222)


def install(cfg, sut_id, version, jobs=None, log=None):
    """Extract (after re-checking the sha256) and colcon-build one SUT version. Idempotent:
    an existing install.json means done. Returns the install.json document."""
    doc = sut_mod.get(cfg, sut_id, version)
    if doc is None:
        raise InstallError("SUT %s %s is not registered" % (sut_id, version))
    done = installed(cfg, sut_id, version)
    if done:
        return done
    p = paths(cfg, sut_id, version)
    arch = os.path.join(p["dir"], doc.get("source_archive") or "%s-%s.src.tar.gz" % (sut_id, version))
    actual = archive.sha256_file(arch)
    if actual != doc["source_sha256"]:
        raise InstallError("source archive sha256 %s != source_sha256 %s" % (actual, doc["source_sha256"]))
    for k in ("src", "build", "install"):
        if os.path.exists(p[k]):            # a half-done earlier attempt
            subprocess.run(["chmod", "-R", "u+w", p[k]], check=False)
            shutil.rmtree(p[k])
    os.makedirs(p["src"])
    with tarfile.open(arch, "r:gz") as tar:
        for m in tar.getmembers():
            if m.name.startswith("/") or ".." in m.name.split("/") or not (m.isreg() or m.isdir() or m.issym()):
                raise InstallError("unsafe member in source archive: %s" % m.name)
        tar.extractall(p["src"])
    pkgs = sorted(x["name"] for x in doc.get("packages", []) if x["role"] == "sut")
    cmd = ("set -e; source /opt/ros/humble/setup.bash; "
           "[ -f %s ] && source %s; "
           "colcon build --base-paths %s --build-base %s --install-base %s --event-handlers console_cohesion+ "
           "%s --cmake-args -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF"
           % (UNDERLAY, UNDERLAY, p["src"], p["build"], p["install"],
              ("--parallel-workers %d" % jobs) if jobs else ""))
    with open(log or p["log"], "ab") as lf:
        r = subprocess.run(["bash", "-c", cmd], cwd=p["dir"], stdout=lf, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        raise InstallError("colcon build failed (exit %d), see %s" % (r.returncode, log or p["log"]))
    missing = [k for k in pkgs if not os.path.isdir(os.path.join(p["install"], k))]
    if missing:
        raise InstallError("packages not installed: %s" % ", ".join(missing))
    _chmod_ro(p["src"])
    _chmod_ro(p["install"])
    meta = {"schema_version": "1.0", "sut_id": sut_id, "version": version, "source_sha256": doc["source_sha256"],
            "installed_at": archive.now_iso(), "packages": pkgs, "underlay": UNDERLAY,
            "install": p["install"], "tree_sha256": tree_sha256(p["install"])}
    archive.write_once(p["meta"], archive.dumps(meta).encode())
    return meta


def verify(cfg, sut_id, version):
    """Problems with an installed SUT version ([] = fine)."""
    meta = installed(cfg, sut_id, version)
    if meta is None:
        return ["SUT %s %s is not installed" % (sut_id, version)]
    reg = sut_mod.get(cfg, sut_id, version)
    if reg is None or reg["source_sha256"] != meta["source_sha256"]:
        return ["SUT %s %s install does not match the registered source_sha256" % (sut_id, version)]
    now = tree_sha256(meta["install"])
    if now != meta["tree_sha256"]:
        return ["SUT %s %s install changed after the build (tree sha256 %s != %s)"
                % (sut_id, version, now[:12], meta["tree_sha256"][:12])]
    return []
