"""Immutable run archive: runs/<run_id>/ with fixed file names.

Rules: a file is written once (temp file + hard link, which fails if the name
exists), made read-only, and its sha256 goes into SHA256SUMS when the folder is
sealed. Nothing is ever overwritten. The only exception is delivery.json, the
delivery *status* of the result package: it is replaced atomically on every state
change and every change is also appended to delivery.jsonl; neither is evidence,
so neither is in SHA256SUMS.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import tempfile

RUN_ID_RE = re.compile(r"^R-(\d{8})-(\d{4})$")
MUTABLE = ("delivery.json", "delivery.jsonl")
SUMS = "SHA256SUMS"


def sha256_file(path, bufsize=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(bufsize)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


_HASH_CACHE = None
_HASH_CACHE_PATH = os.path.join(os.path.expanduser("~"), ".cache", "stlc", "sha256_cache.json")


def sha256_file_cached(path):
    """sha256 of a READ-ONLY file, cached by (realpath, size, mtime_ns, inode). Writable files
    (e.g. a symlink install pointing into src/) are always hashed again, so an edit is never
    missed; the SUT installs are made read-only after their build."""
    global _HASH_CACHE
    real = os.path.realpath(path)
    st = os.stat(real)
    if st.st_mode & 0o222:
        return sha256_file(real)
    if _HASH_CACHE is None:
        try:
            with open(_HASH_CACHE_PATH, encoding="utf-8") as f:
                _HASH_CACHE = json.load(f)
        except (OSError, ValueError):
            _HASH_CACHE = {}
    key = "%s|%d|%d|%d" % (real, st.st_size, st.st_mtime_ns, st.st_ino)
    h = _HASH_CACHE.get(key)
    if h is None:
        h = sha256_file(real)
        _HASH_CACHE[key] = h
        _HASH_CACHE["__dirty__"] = True
    return h


def flush_hash_cache():
    global _HASH_CACHE
    if not _HASH_CACHE or not _HASH_CACHE.pop("__dirty__", False):
        return
    try:
        os.makedirs(os.path.dirname(_HASH_CACHE_PATH), exist_ok=True)
        try:
            with open(_HASH_CACHE_PATH, encoding="utf-8") as f:
                merged = json.load(f)
        except (OSError, ValueError):
            merged = {}
        merged.update(_HASH_CACHE)
        tmp = "%s.%d" % (_HASH_CACHE_PATH, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(merged, f)
        os.replace(tmp, _HASH_CACHE_PATH)
    except OSError:
        pass


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")


def dumps(doc):
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


class AlreadyExists(Exception):
    pass


def write_once(path, data):
    """Atomically create `path` with `data` (bytes); never replaces an existing file."""
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=d)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o444)
        try:
            os.link(tmp, path)
        except FileExistsError:
            raise AlreadyExists(path)
    finally:
        os.unlink(tmp)


def copy_once(src, path, bufsize=1 << 20):
    """Like write_once, but streams a (possibly large) file instead of holding it in memory."""
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=d)
    try:
        with os.fdopen(fd, "wb") as f, open(src, "rb") as s:
            shutil.copyfileobj(s, f, bufsize)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o444)
        try:
            os.link(tmp, path)
        except FileExistsError:
            raise AlreadyExists(path)
    finally:
        os.unlink(tmp)


def replace_atomic(path, data):
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=d)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def allocate_run_id(runs_root, day=None):
    """R-YYYYMMDD-NNNN, unique over EVERY archive root of this machine (ids.py, 2026-11-25):
    the number continues from the largest used on that day in any root; the run folder is
    created here (mkdir = the claim)."""
    from . import ids
    return ids.allocate_run_id(runs_root, day)


class RunFolder:
    def __init__(self, runs_root, run_id):
        self.run_id = run_id
        self.path = os.path.join(runs_root, run_id)
        if not os.path.isdir(self.path):
            raise FileNotFoundError(self.path)

    def p(self, name):
        return os.path.join(self.path, name)

    def exists(self, name):
        return os.path.exists(self.p(name))

    def write_bytes(self, name, data):
        if name in MUTABLE:
            raise ValueError("%s is a status file; use set_delivery" % name)
        write_once(self.p(name), data)

    def write_text(self, name, text):
        self.write_bytes(name, text.encode("utf-8"))

    def write_json(self, name, doc):
        self.write_text(name, dumps(doc))

    def read_json(self, name):
        with open(self.p(name), encoding="utf-8") as f:
            return json.load(f)

    def move_in(self, name, src):
        """Moves a finished file (e.g. the recording) into the folder, read-only."""
        dst = self.p(name)
        if os.path.exists(dst):
            raise AlreadyExists(dst)
        os.chmod(src, 0o444)
        try:
            os.link(src, dst)
            os.unlink(src)
        except OSError:
            shutil.copy2(src, dst + ".part")
            os.chmod(dst + ".part", 0o444)
            os.link(dst + ".part", dst)
            os.unlink(dst + ".part")
            os.unlink(src)

    def files(self):
        return sorted(n for n in os.listdir(self.path)
                      if not n.startswith(".") and os.path.isfile(self.p(n)))

    def seal(self):
        """Writes SHA256SUMS of every evidence file. Returns {name: sha256}."""
        sums = {n: sha256_file(self.p(n)) for n in self.files() if n not in MUTABLE and n != SUMS}
        self.write_text(SUMS, "".join("%s  %s\n" % (h, n) for n, h in sorted(sums.items())))
        return sums

    def sums(self):
        if not self.exists(SUMS):
            return {}
        out = {}
        with open(self.p(SUMS)) as f:
            for line in f:
                h, n = line.rstrip("\n").split("  ", 1)
                out[n] = h
        return out

    def verify(self):
        """List of problems: changed, missing or unlisted evidence files."""
        sums = self.sums()
        if not sums:
            return ["SHA256SUMS missing"]
        probs = []
        for n, h in sums.items():
            if not self.exists(n):
                probs.append("missing " + n)
            elif sha256_file(self.p(n)) != h:
                probs.append("changed " + n)
        for n in self.files():
            if n not in sums and n not in MUTABLE and n != SUMS:
                probs.append("not in SHA256SUMS " + n)
        return probs

    # --- delivery status (the one mutable file) ---------------------------
    def set_delivery(self, doc):
        doc = dict(doc, updated_at=now_iso())
        with open(self.p("delivery.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(doc, sort_keys=True) + "\n")
        replace_atomic(self.p("delivery.json"), dumps(doc).encode("utf-8"))

    def delivery(self):
        return self.read_json("delivery.json") if self.exists("delivery.json") else None


def iter_runs(runs_root):
    if not os.path.isdir(runs_root):
        return
    for n in sorted(os.listdir(runs_root)):
        if RUN_ID_RE.match(n) and os.path.isdir(os.path.join(runs_root, n)):
            yield RunFolder(runs_root, n)
