"""Coverage start-up hook for the Python processes of a twin in coverage mode (EXE-06).

twin_start.sh puts this directory first on PYTHONPATH when the twin runs with
STLC_COVERAGE=1. Every Python process of the twin then starts coverage.py
(COVERAGE_PROCESS_START names the rc file: source = the SUT's IFARLAB Python packages,
parallel data files) and registers its pid in $STLC_COV_DIR/pids/. run_case.sh writes
the context name (the run_id) to $STLC_COV_DIR/context and sends SIGUSR1 to those pids:
the process switches its coverage context and saves its data -- so lines run during a
test case are recorded under that run's context, per process, without restarting the
twin. Non-registered processes are never signalled. The system sitecustomize (Ubuntu:
apport hook) is still run.
"""
import os
import sys

_system = "/usr/lib/python%d.%d/sitecustomize.py" % sys.version_info[:2]
if os.path.exists(_system) and os.path.abspath(os.path.dirname(_system)) != os.path.abspath(os.path.dirname(__file__)):
    try:
        with open(_system) as _f:
            exec(compile(_f.read(), _system, "exec"), {"__name__": "_system_sitecustomize"})
    except Exception:  # noqa: BLE001  the system hook must never break a twin process
        pass


def _start():
    d = os.environ.get("STLC_COV_DIR")
    if not d or not os.environ.get("COVERAGE_PROCESS_START"):
        return
    import signal

    import coverage
    cov = coverage.process_startup()
    if cov is None:
        return
    ctx_file = os.path.join(d, "context")

    def context():
        try:
            with open(ctx_file) as f:
                return f.read().strip() or "twin_start"
        except OSError:
            return "twin_start"

    cov.switch_context(context())

    def on_usr1(signum, frame):
        try:
            cov.switch_context(context())
            cov.save()
        except Exception:  # noqa: BLE001
            pass

    signal.signal(signal.SIGUSR1, on_usr1)
    os.makedirs(os.path.join(d, "pids"), exist_ok=True)
    open(os.path.join(d, "pids", str(os.getpid())), "w").close()


try:
    _start()
except Exception:  # noqa: BLE001
    pass
