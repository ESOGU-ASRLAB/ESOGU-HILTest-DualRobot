"""Chain records that are not runs: ASRLab's defect / patch / rc_report / promotion and
IFARLAB's deployment / twin_fidelity (task doc Gorev 8; the real cell phase writes the
last two later). Each record is schema-checked and stored write-once as

    records_root/<kind>/<id>.json

and indexed, so the chain DEP -> PRM -> RC -> SUT version -> verdicts -> runs ->
evidence -> QCR can be followed (TRC-01, AT-08). IFARLAB only stores and links the
ASRLab records; it never edits them. A record with an existing id is refused (TRC-02).
"""
import json
import os

from . import archive

KINDS = {
    "defect": "defect_id", "patch": "patch_id", "rc_report": "rc_id", "promotion": "promotion_id",
    "deployment": "deployment_id", "twin_fidelity": None,
}


class RecordError(Exception):
    pass


def root(cfg):
    return cfg.get("records_root") or os.path.join(os.path.dirname(cfg["runs_root"]), "records")


def kind_of(doc):
    # most specific id first: a patch, RC or promotion also carries the id it links to
    for kind in ("deployment", "patch", "promotion", "rc_report", "defect"):
        if KINDS[kind] in doc:
            return kind
    if "deviations" in doc and "twin_config_sha256" in doc:
        return "twin_fidelity"
    raise RecordError("unknown record type (no defect_id / patch_id / rc_id / promotion_id / deployment_id)")


def record_id(kind, doc, raw):
    key = KINDS[kind]
    return doc[key] if key else "TF-%s" % archive.sha256_bytes(raw)[:16]


def add(cfg, path):
    """Validate and store one record file. Returns (kind, id)."""
    from .admission import schema_errors
    with open(path, "rb") as f:
        raw = f.read()
    doc = json.loads(raw.decode("utf-8"))
    kind = kind_of(doc)
    errs = schema_errors(cfg, kind, doc)
    if errs:
        raise RecordError("%s schema: %s" % (kind, "; ".join(errs)))
    rid = record_id(kind, doc, raw)
    d = os.path.join(root(cfg), kind)
    os.makedirs(d, exist_ok=True)
    try:
        archive.write_once(os.path.join(d, rid + ".json"), raw)
    except archive.AlreadyExists:
        raise RecordError("%s %s already exists; records are never overwritten (TRC-02)" % (kind, rid))
    try:
        from . import index
        index.add_record(cfg, kind, rid, doc, archive.sha256_bytes(raw))
    except Exception:  # noqa: BLE001  rebuildable
        pass
    return kind, rid


def iter_records(cfg):
    r = root(cfg)
    for kind in KINDS:
        d = os.path.join(r, kind)
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if n.endswith(".json"):
                p = os.path.join(d, n)
                with open(p, "rb") as f:
                    raw = f.read()
                yield kind, n[:-5], json.loads(raw.decode("utf-8")), archive.sha256_bytes(raw)
