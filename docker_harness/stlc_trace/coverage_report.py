"""Per test case SUT code coverage (EXE-06): coverage.xml (Cobertura) of one run.

A twin in coverage mode (twin_start.sh, STLC_COVERAGE=1) runs every Python process with
coverage.py; run_case.sh switches the coverage context to the run_id before the test and
back after it (cov_mark), and each process saves its data. This module reads those data
files (copies; the twin keeps writing) and writes Cobertura XML for ONE context: only the
lines executed while that run's test case was running.

Measured: the IFARLAB Python packages of the SUT (config sut.coverage_packages), every
.py file under their install dirs, executed or not. Upstream forks and C++ are not
measured (2026-11-23 decision; C++ would need a --coverage build of the SUT).
Line coverage only. Deterministic output (no timestamp).
"""
import glob
import os
import shutil
import signal
import tempfile
import xml.etree.ElementTree as ET


def python_files(install_root, packages):
    out = {}
    for pkg in packages:
        files = []
        base = os.path.join(install_root, pkg)
        for dp, dns, fns in os.walk(base, followlinks=True):
            dns[:] = [x for x in dns if x != "__pycache__"]
            for f in fns:
                if f.endswith(".py"):
                    files.append(os.path.realpath(os.path.join(dp, f)))
        out[pkg] = sorted(set(files))
    return out


def statements(path):
    from coverage.parser import PythonParser
    try:
        p = PythonParser(filename=path)
        p.parse_source()
        return sorted(p.statements)
    except Exception:  # noqa: BLE001  not parsable: no statements counted
        return []


def mark(cov_dir, context):
    """Switch the coverage context of every registered twin process and make it save."""
    if not cov_dir or not os.path.isdir(cov_dir):
        return 0
    tmp = os.path.join(cov_dir, "context.tmp")
    with open(tmp, "w") as f:
        f.write(context)
    os.replace(tmp, os.path.join(cov_dir, "context"))
    n = 0
    for p in glob.glob(os.path.join(cov_dir, "pids", "*")):
        try:
            os.kill(int(os.path.basename(p)), signal.SIGUSR1)
            n += 1
        except (ValueError, ProcessLookupError, PermissionError):
            try:
                os.remove(p)
            except OSError:
                pass
    return n


def executed_lines(cov_dir, context):
    """{realpath: set(lines)} executed under `context` (exact match), from all data files."""
    from coverage import CoverageData
    import re
    out = {}
    tmp = tempfile.mkdtemp(prefix="stlc_cov_")
    try:
        for f in glob.glob(os.path.join(cov_dir, ".coverage*")):
            dst = os.path.join(tmp, os.path.basename(f))
            shutil.copyfile(f, dst)
            data = CoverageData(basename=dst)
            try:
                data.read()
            except Exception:  # noqa: BLE001  half-written file: skip
                continue
            data.set_query_contexts(["^%s$" % re.escape(context)])
            for fn in data.measured_files():
                lines = data.lines(fn) or []
                if lines:
                    out.setdefault(os.path.realpath(fn), set()).update(lines)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def cobertura(install_root, packages, executed):
    files = python_files(install_root, packages)
    root = ET.Element("coverage")
    srcs = ET.SubElement(root, "sources")
    ET.SubElement(srcs, "source").text = install_root
    pk = ET.SubElement(root, "packages")
    total_valid = total_cov = 0
    for pkg in packages:
        p_valid = p_cov = 0
        pe = ET.SubElement(pk, "package", name=pkg)
        classes = ET.SubElement(pe, "classes")
        for f in files.get(pkg, []):
            st = statements(f)
            hit = executed.get(f, set())
            ce = ET.SubElement(classes, "class", name=os.path.basename(f),
                               filename=os.path.relpath(f, os.path.realpath(install_root))
                               if f.startswith(os.path.realpath(install_root)) else f)
            ET.SubElement(ce, "methods")
            le = ET.SubElement(ce, "lines")
            c = 0
            for ln in st:
                h = 1 if ln in hit else 0
                c += h
                ET.SubElement(le, "line", number=str(ln), hits=str(h))
            ce.set("line-rate", "%.4f" % (c / len(st) if st else 0.0))
            ce.set("branch-rate", "0")
            p_valid += len(st)
            p_cov += c
        pe.set("line-rate", "%.4f" % (p_cov / p_valid if p_valid else 0.0))
        pe.set("branch-rate", "0")
        pe.set("complexity", "0")
        total_valid += p_valid
        total_cov += p_cov
    root.set("line-rate", "%.4f" % (total_cov / total_valid if total_valid else 0.0))
    root.set("branch-rate", "0")
    root.set("lines-covered", str(total_cov))
    root.set("lines-valid", str(total_valid))
    root.set("branches-covered", "0")
    root.set("branches-valid", "0")
    root.set("complexity", "0")
    root.set("version", "coverage.py (stlc_trace)")
    root.set("timestamp", "0")
    return b'<?xml version="1.0" ?>\n' + ET.tostring(root) + b"\n", total_cov, total_valid


def build(cov_dir, context, install_root, packages):
    return cobertura(install_root, packages, executed_lines(cov_dir, context))
