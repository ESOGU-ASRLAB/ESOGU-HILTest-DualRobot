"""SUT versions: source archive, sut_release.json and the immutable SUT store.

A SUT version (decision 22) is sut_id + version (SemVer) + commit + source_sha256,
source_sha256 = sha256 of the source archive's exact bytes. The store keeps every
registered version write-once under

    sut_root/<sut_id>/<version>/sut_release.json
                               /<sut_id>-<version>.src.tar.gz

The same version with another source_sha256 is refused (INT-02); registering the
same bytes again is a no-op. Installing a version (colcon build into its own
install dir) is in sut_install.py.

make_release() is the IFARLAB QC team's packaging helper: it archives the SUT
packages of the workspace deterministically (sorted, mtime 0, uid/gid 0, gzip
mtime 0), so the same sources always give the same source_sha256, and writes a
sut_release.json next to it. Pinned dependencies are hashed the same way but not
archived (2026-11-23 decision: hash recorded, no coverage / mutation).
"""
import gzip
import io
import json
import os
import re
import tarfile

from . import archive

SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z.-]+)?$")


class SutError(Exception):
    pass


# --------------------------------------------------------------------------- packaging

def _walk(root, exclude):
    """Files under root (relative paths, sorted), skipping excluded dir names."""
    out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d not in exclude)
        for f in fns:
            if f.endswith((".pyc", ".pyo")):
                continue
            full = os.path.join(dp, f)
            if os.path.islink(full) or os.path.isfile(full):
                out.append(os.path.relpath(full, root))
    return sorted(out)


def _add(tar, arcname, full):
    if os.path.islink(full):
        ti = tarfile.TarInfo(arcname)
        ti.type = tarfile.SYMTYPE
        ti.linkname = os.readlink(full)
        data = None
    else:
        ti = tarfile.TarInfo(arcname)
        ti.size = os.path.getsize(full)
        data = open(full, "rb")
    ti.mtime = 0
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = "sut"
    ti.mode = 0o755 if (not os.path.islink(full) and os.access(full, os.X_OK)) else 0o644
    try:
        tar.addfile(ti, data)
    finally:
        if data:
            data.close()


def write_tree_tar(fileobj, trees, exclude):
    """trees: [(arc_prefix, source_dir)] in the given order. Deterministic uncompressed tar."""
    with tarfile.open(fileobj=fileobj, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for prefix, src in trees:
            for rel in _walk(src, exclude):
                _add(tar, "%s/%s" % (prefix, rel), os.path.join(src, rel))


def tree_sha256(src, exclude):
    """sha256 of the deterministic tar of one directory (package hash)."""
    import hashlib
    h = hashlib.sha256()

    class W:
        def write(self, b):
            h.update(b)
            return len(b)

        def tell(self):
            return 0
    write_tree_tar(W(), [(os.path.basename(src.rstrip("/")), src)], exclude)
    return h.hexdigest()


def make_release(cfg, version, out_dir, previous_version=None, fixes=(), commit=None,
                 requirements_set_version=None, released_at=None):
    """Archives the SUT packages and writes <out>/<sut_id>-<version>.src.tar.gz and
    <out>/sut_release.json. Returns (release_doc, archive_path)."""
    if not SEMVER_RE.match(version):
        raise SutError("version %r is not SemVer" % version)
    s = cfg["sut"]
    src_root = cfg["src_root"]
    exclude = set(s["exclude_dirs"])
    os.makedirs(out_dir, exist_ok=True)
    name = "%s-%s.src.tar.gz" % (s["sut_id"], version)
    path = os.path.join(out_dir, name)
    trees = [(pkg, os.path.join(src_root, rel)) for pkg, rel in sorted(s["packages"].items())]
    for _p, d in trees:
        if not os.path.isfile(os.path.join(d, "package.xml")):
            raise SutError("SUT package dir without package.xml: %s" % d)
    tmp = path + ".part"
    with open(tmp, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6) as gz:
            write_tree_tar(gz, trees, exclude)
    os.replace(tmp, path)
    packages = []
    for pkg, d in trees:
        packages.append({"name": pkg, "role": "sut", "language": _language(d), "sha256": tree_sha256(d, exclude)})
    for pkg, rel in sorted(s["pinned_dependencies"].items()):
        d = os.path.join(src_root, rel)
        packages.append({"name": pkg, "role": "pinned_dependency", "language": _language(d),
                         "sha256": tree_sha256(d, exclude)})
    if requirements_set_version is None and os.path.exists(cfg["requirements_path"]):
        with open(cfg["requirements_path"], encoding="utf-8") as f:
            requirements_set_version = json.load(f)["requirements_set_version"]
    doc = {
        "schema_version": "1.0", "sut_id": s["sut_id"], "version": version, "commit": commit,
        "source_sha256": archive.sha256_file(path), "source_archive": name,
        "requirements_set_version": requirements_set_version or "unknown",
        "build": {"image": None, "image_digest": None},
        "previous_version": previous_version, "fixes": sorted(fixes),
        "packages": packages, "released_at": released_at or archive.now_iso(),
    }
    with open(os.path.join(out_dir, "sut_release.json"), "w", encoding="utf-8") as f:
        f.write(archive.dumps(doc))
    return doc, path


def _language(d):
    py = cpp = 0
    for dp, dns, fns in os.walk(d):
        dns[:] = [x for x in dns if x not in (".git", "build", "install", "log")]
        for f in fns:
            if f.endswith(".py"):
                py += 1
            elif f.endswith((".cpp", ".cc", ".hpp", ".h", ".c")):
                cpp += 1
    langs = [n for n, c in (("Python", py), ("C++", cpp)) if c]
    return ", ".join(langs) or "config"


# --------------------------------------------------------------------------- store

def version_dir(cfg, sut_id, version):
    return os.path.join(cfg["sut_root"], sut_id, version)


def get(cfg, sut_id, version):
    """The registered sut_release.json, or None."""
    p = os.path.join(version_dir(cfg, sut_id, version), "sut_release.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def list_versions(cfg):
    out = []
    root = cfg["sut_root"]
    for sid in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        for ver in sorted(os.listdir(os.path.join(root, sid))):
            doc = get(cfg, sid, ver)
            if doc:
                out.append(doc)
    return out


def register(cfg, release_path, archive_path):
    """Takes a released SUT version into the immutable store. Returns (doc, created).
    Raises SutError: schema error, archive sha256 != source_sha256, same version with
    another sha256 (INT-02), previous_version not registered."""
    from .admission import schema_errors
    with open(release_path, "rb") as f:
        raw = f.read()
    doc = json.loads(raw.decode("utf-8"))
    errs = schema_errors(cfg, "sut_release", doc)
    if errs:
        raise SutError("sut_release.json schema: " + "; ".join(errs))
    actual = archive.sha256_file(archive_path)
    if actual != doc["source_sha256"]:
        raise SutError("source archive sha256 %s != source_sha256 %s" % (actual, doc["source_sha256"]))
    old = get(cfg, doc["sut_id"], doc["version"])
    if old is not None:
        if old["source_sha256"] != doc["source_sha256"]:
            raise SutError("%s %s is already registered with source_sha256 %s; a version never changes "
                           "(INT-02): release a new version" % (doc["sut_id"], doc["version"], old["source_sha256"]))
        try:                     # a shared store: this config's index may not know the version yet
            from . import index
            index.add_sut_release(cfg, old)
        except Exception:  # noqa: BLE001
            pass
        return old, False
    if doc.get("previous_version") and get(cfg, doc["sut_id"], doc["previous_version"]) is None:
        raise SutError("previous_version %s is not registered" % doc["previous_version"])
    d = version_dir(cfg, doc["sut_id"], doc["version"])
    os.makedirs(d, exist_ok=True)
    name = doc.get("source_archive") or "%s-%s.src.tar.gz" % (doc["sut_id"], doc["version"])
    archive.copy_once(archive_path, os.path.join(d, name))
    archive.write_once(os.path.join(d, "sut_release.json"), raw)   # last: marks the version complete
    try:
        from . import index
        index.add_sut_release(cfg, doc)
    except Exception:  # noqa: BLE001  the index is rebuildable from the store
        pass
    return doc, True


def check_reference(cfg, ref):
    """Problems with a manifest's sut reference {sut_id, version, source_sha256}."""
    doc = get(cfg, ref["sut_id"], ref["version"])
    if doc is None:
        return ["SUT %s %s is not registered at IFARLAB" % (ref["sut_id"], ref["version"])]
    if doc["source_sha256"] != ref["source_sha256"]:
        return ["SUT %s %s source_sha256 %s != registered %s" % (ref["sut_id"], ref["version"],
                                                                ref["source_sha256"], doc["source_sha256"])]
    return []
