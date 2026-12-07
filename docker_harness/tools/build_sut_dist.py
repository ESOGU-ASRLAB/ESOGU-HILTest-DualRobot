#!/usr/bin/env python3
"""SUT release packages for ASRLab (INT-01; 2026-11-25), as the IFARLAB QC team gives them.

    python3 tools/build_sut_dist.py [--out ~/stlc_runs/sut_dist] [--from ~/stlc_runs/ip1_acceptance/sut]

For SUT 1.0.0, 1.1.0 and 1.2.0 one deterministic tar ~/stlc_runs/sut_dist/IFARLAB-QC-<v>.sut.tar:
    IFARLAB-QC-<v>.src.tar.gz   the source archive (only the SUT packages, group A); its bytes are
                                those of the version registered at IFARLAB (same source_sha256)
    sut_release.json            kind release, previous_version, fixes, notes; pinned upstream forks
                                are hash references only (packages[].role = pinned_dependency)
    requirements.json           the current QCR set QCR-2026-11-24
    README.md                   what the version is (1.1.0: INJECTED FAULT)
    SHA256SUMS                  sha256 of the four files above
Next to each tar: <tar>.sha256. Also SUT_DIST.md: every package and file sha256, sizes.
A package that exists with other bytes is refused (a SUT version never changes).

Delivery to ASRLab (2026-11-25 decision): ONLY 1.0.0 and 1.1.0 are given to ASRLab. 1.2.0 is
NOT delivered (TESLIM EDILMEZ): it stays at IFARLAB under sut_dist/teslim_edilmez/ with a marker
file; TESLIM.json lists what may be given. In the joint test the fix is released as 1.2.1 from
the same source, with the defect id ASRLab opens:

    python3 tools/build_sut_dist.py --release 1.2.1 --fix D-2026-NNNN
        -> sut_dist/IFARLAB-QC-1.2.1.sut.tar (previous_version 1.1.0, source = 1.0.0's bytes,
           fixes = [D-2026-NNNN]); --store ~/stlc_runs/sut gives the store with the 1.0.0 archive
"""
import argparse
import copy
import hashlib
import io
import json
import os
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
REQS = os.path.join(HARNESS, "contracts", "examples", "requirements.QCR-2026-11-24.json")
SUT_ID = "IFARLAB-QC"
RELEASED_AT = "2026-11-25T12:00:00+03:00"
MTIME = 1795597200            # 2026-11-25 12:00 +03:00
VERSIONS = {
    "1.0.0": {"deliver": True, "previous_version": None, "fixes": [], "notes": [
        "Baseline release: the SUT packages of the IFARLAB workspace (group A) as of 2026-11-23.",
        "Reference motions REF_001, REF_002, REF_004 pass (QCR-001, QCR-002)."],
        "readme": "Temel sürüm. IFARLAB workspace'indeki SUT paketleri (A grubu), 23 Kasım 2026 hâli."},
    "1.1.0": {"deliver": True, "previous_version": "1.0.0", "fixes": [], "notes": [
        "INJECTED FAULT (AT-02 demonstration, not a real release): in sim_ifarlab_moveit_config/config/"
        "joint_limits.yaml the six UR10e joints get HALF of their URDF velocity limit.",
        "Expected: REF_001 takes ~20.5 s (sim) > 20 s, QCR-001 FAIL with fail_cause sut and a regression "
        "against 1.0.0; QCR-002 stays PASS. Never to be installed on the real cell."],
        "readme": "**ENJEKTE HATALI SÜRÜM (AT-02 gösterimi; gerçek bir sürüm değildir).** "
                  "`sim_ifarlab_moveit_config/config/joint_limits.yaml` içinde UR10e'nin altı ekleminin hız "
                  "limiti URDF değerinin yarısına indirildi. Beklenen: REF_001 yaklaşık 20,5 s (sim) > 20 s, "
                  "QCR-001 FAIL (`fail_cause = sut`) ve 1.0.0'a göre gerileme; QCR-002 PASS kalır. "
                  "Gerçek hücreye hiçbir zaman kurulmaz."},
    "1.2.0": {"deliver": False, "previous_version": "1.1.0", "fixes": ["D-2026-0001"], "notes": [
        "Fix of the injected fault of 1.1.0: the source is byte-identical to 1.0.0 (same source_sha256).",
        "fixes D-2026-0001: the defect id used for this fault in IFARLAB's trial archive (MOCK there). If "
        "ASRLab opens the defect under another id in the joint test, the id is reconciled in the report; a "
        "registered SUT version is never edited."],
        # the package bytes of 1.2.0 stay as built on 2026-11-25; "not delivered" is marked by its folder
        # (teslim_edilmez/), a marker file, TESLIM.json and SUT_DIST.md
        "readme": "1.1.0'daki enjekte hatanın düzeltmesi. Kaynak 1.0.0 ile bayt bayt aynı (aynı `source_sha256`). "
                  "`fixes: [\"D-2026-0001\"]`: bu hata için IFARLAB deneme arşivinde kullanılan kimlik (orada MOCK). "
                  "ASRLab ortak testte hatayı başka bir kimlikle açarsa eşleme raporda yapılır; kayıtlı sürüm değiştirilmez."},
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def tar_bytes(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name, data in sorted(members.items()):
            ti = tarfile.TarInfo(name)
            ti.size, ti.mtime, ti.mode, ti.uid, ti.gid, ti.uname, ti.gname = len(data), MTIME, 0o644, 0, 0, "", ""
            tar.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def build(src_store, version):
    spec = VERSIONS[version]
    src_ver = spec.get("source_of", version)
    reg_dir = os.path.join(src_store, SUT_ID, src_ver)
    with open(os.path.join(reg_dir, "sut_release.json"), encoding="utf-8") as f:
        reg = json.load(f)
    src_name = reg.get("source_archive") or "%s-%s.src.tar.gz" % (SUT_ID, src_ver)
    with open(os.path.join(reg_dir, src_name), "rb") as f:
        arch = f.read()
    arch_name = "%s-%s.src.tar.gz" % (SUT_ID, version)
    if sha(arch) != reg["source_sha256"]:
        raise SystemExit("%s: archive sha256 differs from the registered source_sha256" % version)
    with open(REQS, "rb") as f:
        reqs = f.read()
    rel = {"schema_version": "1.0", "sut_id": SUT_ID, "version": version, "kind": "release",
           "commit": reg.get("commit"), "source_sha256": reg["source_sha256"], "source_archive": arch_name,
           "requirements_set_version": json.loads(reqs)["requirements_set_version"],
           "build": reg.get("build") or {"image": None, "image_digest": None},
           "previous_version": spec["previous_version"], "fixes": spec["fixes"], "notes": spec["notes"],
           "packages": copy.deepcopy(reg["packages"]), "released_at": RELEASED_AT}
    rel_b = (json.dumps(rel, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()
    sut_pk = [p["name"] for p in rel["packages"] if p["role"] == "sut"]
    pin_pk = ["%s (%s)" % (p["name"], p["sha256"][:12]) for p in rel["packages"] if p["role"] == "pinned_dependency"]
    readme = ("# %s %s — SUT sürüm paketi\n\n%s\n\n"
              "| Dosya | İçerik |\n|---|---|\n"
              "| `%s` | Kaynak arşivi: yalnız SUT paketleri (A grubu): %s |\n"
              "| `sut_release.json` | `kind: release`, `previous_version: %s`, `fixes: %s`, `notes` |\n"
              "| `requirements.json` | Geçerli QCR seti `QCR-2026-11-24` (QCR-001, QCR-002; ikisi de `mandatory`) |\n"
              "| `SHA256SUMS` | Bu dört dosyanın sha256'sı (`sha256sum -c SHA256SUMS`) |\n\n"
              "- **`source_sha256`:** `%s`.\n"
              "- **Sabitlenmiş bağımlılıklar.** Upstream fork'lar arşivde yok; yalnız hash referansı olarak "
              "`sut_release.json` → `packages[role=pinned_dependency]` içinde: %s.\n"
              "- **Kural.** Sürüm değiştirilemez: aynı `version` başka bir sha256 ile gelirse reddedilir (INT-02).\n"
              % (SUT_ID, version, spec["readme"], arch_name, ", ".join(sut_pk), spec["previous_version"],
                 json.dumps(spec["fixes"]), rel["source_sha256"], ", ".join(pin_pk))).encode()
    files = {arch_name: arch, "sut_release.json": rel_b, "requirements.json": reqs, "README.md": readme}
    files["SHA256SUMS"] = "".join("%s  %s\n" % (sha(d), n) for n, d in sorted(files.items())).encode()
    return tar_bytes(files), files, rel


def fix_release_spec(version, defect_id):
    """The joint-test fix release: same source as 1.0.0 (and the withheld 1.2.0), previous 1.1.0."""
    return {"deliver": True, "previous_version": "1.1.0", "fixes": [defect_id], "source_of": "1.0.0", "notes": [
        "Fix of the injected fault of 1.1.0, released in the joint test for ASRLab's defect %s." % defect_id,
        "The source is byte-identical to 1.0.0 (same source_sha256)."],
        "readme": "1.1.0'daki enjekte hatanın düzeltmesi; ortak testte ASRLab'ın açtığı `%s` hatası için "
                  "yayınlandı. Kaynak 1.0.0 ile bayt bayt aynı (aynı `source_sha256`)." % defect_id}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.expanduser("~/stlc_runs/sut_dist"))
    ap.add_argument("--from", dest="src", default=os.path.expanduser("~/stlc_runs/ip1_acceptance/sut"))
    ap.add_argument("--release", help="build ONLY this fix release (joint test), e.g. 1.2.1")
    ap.add_argument("--fix", help="defect id ASRLab opened (with --release)")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    if a.release:
        if not a.fix:
            raise SystemExit("--release needs --fix D-YYYY-NNNN (the defect id ASRLab opened)")
        VERSIONS.clear()
        VERSIONS[a.release] = fix_release_spec(a.release, a.fix)
    rows, lines = [], []
    for v in sorted(VERSIONS):
        data, files, rel = build(a.src, v)
        name = "%s-%s.sut.tar" % (SUT_ID, v)
        outdir = a.out if VERSIONS[v]["deliver"] else os.path.join(a.out, "teslim_edilmez")
        os.makedirs(outdir, exist_ok=True)
        p = os.path.join(outdir, name)
        if os.path.exists(p):
            with open(p, "rb") as f:
                if f.read() != data:
                    raise SystemExit("REFUSED: %s exists with other bytes (a SUT version never changes)" % p)
        else:
            with open(p + ".part", "wb") as f:
                f.write(data)
            os.replace(p + ".part", p)
        with open(p + ".sha256", "w") as f:
            f.write("%s  %s\n" % (sha(data), name))
        if not VERSIONS[v]["deliver"]:
            with open(p + ".TESLIM_EDILMEZ.txt", "w", encoding="utf-8") as f:
                f.write("TESLIM EDILMEZ / NOT TO BE DELIVERED: %s %s is never given to ASRLab (decision of "
                        "2026-11-25). In the joint test the fix is released as 1.2.1 with ASRLab's defect id.\n"
                        % (SUT_ID, v))
        rows.append((name, len(data), sha(data), files, rel))
    if a.release:
        for name, size, s_, _f, rel in rows:
            print("%s  %s  %.1f MB  fixes %s" % (s_, name, size / 1e6, rel["fixes"]))
        _update_teslim(a.out)
        return 0
    for name, size, s, files, rel in rows:
        teslim = "**teslim edilir** (ASRLab'a verilir)" if VERSIONS[rel["version"]]["deliver"] else \
            "**TESLİM EDİLMEZ** (ASRLab'a verilmez; `teslim_edilmez/` altında)"
        lines.append("## %s — %s\n\n- **Paket sha256:** `%s`\n- **Boyut:** %s bayt (%.1f MB)\n- **SUT:** %s %s; "
                     "`previous_version: %s`; `fixes: %s`\n\n| Dosya | Boyut (bayt) | sha256 |\n|---|---|---|\n"
                     % (name, teslim, s, format(size, ","), size / 1e6, rel["sut_id"], rel["version"],
                        rel["previous_version"], json.dumps(rel["fixes"])))
        for n, d in sorted(files.items()):
            lines.append("| `%s` | %s | `%s` |\n" % (n, format(len(d), ","), sha(d)))
        lines.append("\n")
    md = ("# SUT sürüm paketleri (ASRLab'a; INT-01) — 25 Kasım 2026\n\n"
          "Her paket deterministik bir tar arşividir. Kaynak arşivinin baytları IFARLAB'da kayıtlı sürümle "
          "aynıdır.\n\n**SUT 1.1.0 enjekte hatalı bir sürümdür** (AT-02 gösterimi): UR10e eklem hız limitleri "
          "yarıya indirildi.\n\n**ASRLab'a yalnız 1.0.0 ve 1.1.0 verilir.** 1.2.0 teslim edilmez "
          "(`teslim_edilmez/`; 25 Kasım 2026 kararı). Ortak testte düzeltme, ASRLab'ın açtığı hata kimliğiyle "
          "aynı kaynaktan 1.2.1 olarak yayınlanır (`tools/build_sut_dist.py --release 1.2.1 --fix D-…`). "
          "Teslim edilebilecek paketlerin listesi `TESLIM.json`'dadır.\n\n" + "".join(lines))
    with open(os.path.join(a.out, "SUT_DIST.md"), "w", encoding="utf-8") as f:
        f.write(md)
    _update_teslim(a.out)
    for name, size, s, _f, rel in rows:
        print("%s  %s  %.1f MB  %s" % (s, name, size / 1e6,
                                       "deliver" if VERSIONS[rel["version"]]["deliver"] else "NOT DELIVERED"))
    return 0


def _update_teslim(out):
    """TESLIM.json: the packages that may be given to ASRLab (top level of sut_dist only)."""
    items = []
    for n in sorted(os.listdir(out)):
        if n.endswith(".sut.tar"):
            with open(os.path.join(out, n + ".sha256")) as f:
                items.append({"package": n, "sha256": f.read().split()[0]})
    withheld = sorted(n for n in os.listdir(os.path.join(out, "teslim_edilmez"))
                      if n.endswith(".sut.tar")) if os.path.isdir(os.path.join(out, "teslim_edilmez")) else []
    doc = {"rule": "Only the packages listed in 'deliver' are given to ASRLab. Everything under teslim_edilmez/ "
                   "is never delivered (2026-11-25).", "deliver": items, "not_delivered": withheld}
    with open(os.path.join(out, "TESLIM.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    sys.exit(main())
