"""
STLC Manager Digital Twin tab -- backend.

Three jobs, all for the digital-twin pool that STLC Manager (ASRLAB) runs its
generated tests against (docker_harness/twins/, ifarlab_digital_twin.launch.py):

  1. Status: which twins exist, whether their simulation is running, whether
     their robots are moving, which STLC test is on which twin and how the last
     one ended. Polled by the browser through GET /api/stlc/twins.
  2. Pool control: start / stop the pool with docker_harness/twins/twins.sh
     (POST /api/stlc/pool).
  3. Twin view: the fixed web_camera of the chosen twin (gz-transport, scaled
     down, MJPEG on /stream/twin_camera; one twin at a time, dropped when nobody
     watches), and Gazebo GUI windows (`gz sim -g`) of chosen twins, opened
     minimized on the desktop taskbar as "twinN — Gazebo" (RAM check, limit).
  4. Test runs: STLC test files sent through run_test.sh like STLC Manager does.

Twin N runs in ROS_DOMAIN_ID 10+N and Gazebo partition "twinN". Everything here
reads the twins through gz-transport (one Node per partition) and systemd /
docker / log files -- no ROS 2 participant is created, so 16 twins cost this
process 16 lightweight gz subscriptions and nothing else.
"""

import glob
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time

from flask import Blueprint, Response, jsonify, request

bp = Blueprint("stlc_twins", __name__)

HOME = os.path.expanduser("~")
TWINS_SH = os.path.join(HOME, "colcon_ws/src/docker_harness/twins/twins.sh")
RUN_TEST_SH = os.path.join(HOME, "colcon_ws/src/docker_harness/twins/run_test.sh")
VALIDATOR = os.path.join(HOME, "colcon_ws/src/docker_harness/validate_generated.py")
STLC_RUNS = os.path.join(HOME, "stlc_runs")
LOG_DIR = os.environ.get("HARNESS_LOG_DIR", os.path.join(HOME, "stlc_runs/logs"))   # pre-run_id logs
RUNS_ROOT = os.environ.get("STLC_RUNS_ROOT", os.path.join(HOME, "stlc_runs/runs"))

WORLD = "ifarlab"
STATS_TOPIC = f"/world/{WORLD}/stats"
JOINT_TOPIC = f"/world/{WORLD}/model/whole_cell_sim/joint_state"
UR_JOINTS = (
    "sim_ur10e_base_to_robot_mount", "sim_ur10e_shoulder_pan_joint",
    "sim_ur10e_shoulder_lift_joint", "sim_ur10e_elbow_joint",
    "sim_ur10e_wrist_1_joint", "sim_ur10e_wrist_2_joint", "sim_ur10e_wrist_3_joint",
)
KAWASAKI_JOINTS = tuple(f"sim_kawasaki_joint{i}" for i in range(1, 7))

MOVING_VEL = 0.01      # rad/s (m/s for the rail): above this a joint counts as moving
MIN_UPTIME = 60        # s; run_test.sh does not use a twin younger than this either
STATS_STALE = 3.0      # s without /stats -> the simulation is not answering
JOINT_MSGS_PER_SEC = 5  # the topic runs at 100 Hz per twin; 5 is plenty for a flag
POLL_PERIOD = 2.0      # s between systemd / docker / log scans
CAM_TOPIC = "/web_camera/image"
CAM_WIDTH = int(os.environ.get("STLC_CAM_WIDTH", 960))
CAM_HEIGHT = int(os.environ.get("STLC_CAM_HEIGHT", 540))
CAM_FPS = float(os.environ.get("STLC_CAM_FPS", 10))
CAM_IDLE_CLOSE = 30    # s without a viewer pulling frames -> the camera subscription is dropped
GUI_MAX = int(os.environ.get("STLC_GUI_MAX", 4))          # Gazebo GUI windows open at once
GUI_RAM_GB = 1.5                                           # measured per GUI
GUI_RAM_RESERVE_GB = float(os.environ.get("STLC_GUI_RAM_RESERVE_GB", 4))
# stderr of the GUI client, for troubleshooting a view that fails to open
VIEW_LOG = os.path.join(HOME, ".ros/twins/gui_viewer.log")


def _run(cmd, timeout=10, env=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, **env) if env else None)
        return r.returncode, r.stdout, r.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, "", str(e)


def _uptime_s():
    with open("/proc/uptime") as f:
        return float(f.read().split()[0])


# ==============================================================================
# Twin discovery: systemd units (twins.sh) and twins started by hand
# ==============================================================================

def _systemd_twins():
    """{n: {"unit_state", "since_mono", "mem"}} for twin@N units that are not inactive."""
    rc, out, _ = _run(["systemctl", "--user", "list-units", "twin@*.service", "--all",
                       "--plain", "--no-legend"])
    units = {}
    for line in out.splitlines():
        parts = line.split()
        m = re.match(r"twin@(\d+)\.service$", parts[0]) if parts else None
        if m and len(parts) >= 3 and parts[2] in ("active", "activating", "deactivating"):
            units[int(m.group(1))] = {"unit_state": parts[2]}
    if not units:
        return {}
    names = [f"twin@{n}.service" for n in sorted(units)]
    rc, out, _ = _run(["systemctl", "--user", "show", *names,
                       "-p", "Id,ActiveEnterTimestampMonotonic,MemoryCurrent"])
    for block in out.strip().split("\n\n"):
        kv = dict(l.split("=", 1) for l in block.splitlines() if "=" in l)
        m = re.match(r"twin@(\d+)\.service$", kv.get("Id", ""))
        if not m or int(m.group(1)) not in units:
            continue
        u = units[int(m.group(1))]
        try:
            u["since_mono"] = int(kv.get("ActiveEnterTimestampMonotonic", "0")) / 1e6
        except ValueError:
            u["since_mono"] = 0
        mem = kv.get("MemoryCurrent", "")
        u["mem"] = int(mem) if mem.isdigit() else None
    return units


def _hand_started_twins():
    """{n: {"since_mono"}} for ifarlab_digital_twin launches not run by a twin@ unit."""
    found = {}
    hz = os.sysconf("SC_CLK_TCK")
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ")
            if b"ros2 launch" not in cmd or b"ifarlab_digital_twin" not in cmd:
                continue
            with open(f"/proc/{pid}/cgroup") as f:
                if "/twin@" in f.read():
                    continue
            with open(f"/proc/{pid}/environ", "rb") as f:
                env = f.read().split(b"\0")
            part = next((e[len(b"GZ_PARTITION="):].decode() for e in env
                         if e.startswith(b"GZ_PARTITION=")), "")
            m = re.fullmatch(r"twin(\d+)", part)
            if not m:
                continue
            with open(f"/proc/{pid}/stat") as f:
                start_ticks = int(f.read().rsplit(")", 1)[1].split()[19])
            found[int(m.group(1))] = {"since_mono": start_ticks / hz}
        except (OSError, ValueError, IndexError):
            continue
    return found


def _run_file(run_id):
    """Original file name of a run (runs/<run_id>/admission.json), or None."""
    try:
        with open(os.path.join(RUNS_ROOT, run_id, "admission.json")) as f:
            return json.load(f).get("original_filename")
    except (OSError, ValueError):
        return None


def _running_tests():
    """{n: {"file", "run_id", "running_for"}} from the harness containers run_test.sh
    names stlc-twinN-<run_id> (before traceability: stlc-twinN-<file>)."""
    rc, out, _ = _run(["docker", "ps", "--filter", "name=^stlc-twin",
                       "--format", "{{.Names}}\t{{.RunningFor}}"])
    tests = {}
    for line in out.splitlines():
        name, _, running_for = line.partition("\t")
        m = re.match(r"stlc-twin(\d+)-(.+)$", name)
        if m:
            rid = m.group(2) if re.match(r"^R-\d{8}-\d{4}$", m.group(2)) else None
            tests[int(m.group(1))] = {"file": (_run_file(rid) if rid else None) or m.group(2) + ".py",
                                      "run_id": rid, "running_for": running_for.replace(" ago", "")}
    return tests


def _last_results():
    """{n: {...}}: the newest finished run of each twin -- runs/<run_id>/env.json
    (+ verdict.json), or an older ~/stlc_runs/logs/<file>.twinN.log if newer."""
    results = _last_run_results()
    newest = {}
    for path in glob.glob(os.path.join(LOG_DIR, "*.twin*.log")):
        m = re.search(r"\.twin(\d+)\.log$", path)
        if not m:
            continue
        n = int(m.group(1))
        try:
            mt = os.path.getmtime(path)
        except OSError:
            continue
        if n not in newest or mt > newest[n][0]:
            newest[n] = (mt, path)
    for n, (mt, path) in newest.items():
        if n in results and results[n]["finished_at"] >= mt:
            continue
        try:
            with open(path, "rb") as f:
                f.seek(max(0, os.path.getsize(path) - 16384))
                tail = f.read().decode("utf-8", "replace")
        except OSError:
            continue
        exit_m = re.findall(r"\[harness\] test finished with exit code (\d+)", tail)
        reset_m = re.findall(r"\[harness\] reset: status=(\w+)", tail)
        results[n] = {
            "file": os.path.basename(path).rsplit(".twin", 1)[0] + ".py",
            "exit_code": int(exit_m[-1]) if exit_m else None,
            "timed_out": "[harness] test timed out" in tail,
            "reset": reset_m[-1] if reset_m else None,
            "finished_at": mt,
        }
    return results


_RUN_CACHE = {}


def _last_run_results(scan=400):
    """Newest finished run per twin from the run archive (the last `scan` runs)."""
    if not os.path.isdir(RUNS_ROOT):
        return {}
    names = sorted((d for d in os.listdir(RUNS_ROOT) if re.match(r"^R-\d{8}-\d{4}$", d)), reverse=True)[:scan]
    out = {}
    for rid in names:
        info = _RUN_CACHE.get(rid)
        if info is None:
            d = os.path.join(RUNS_ROOT, rid)
            try:
                with open(os.path.join(d, "env.json")) as f:
                    env = json.load(f)
            except (OSError, ValueError):
                continue          # still running (env.json is written at the end)
            verdicts, reset = [], None
            try:
                with open(os.path.join(d, "verdict.json")) as f:
                    v = json.load(f)
                verdicts = [t["verdict"] for t in v.get("test_cases", [])]
            except (OSError, ValueError):
                pass
            try:
                with open(os.path.join(d, "run_meta.json")) as f:
                    reset = json.load(f).get("reset_status")
            except (OSError, ValueError):
                pass
            info = {"twin": env.get("twin"), "file": env.get("original_filename"), "run_id": rid,
                    "exit_code": env.get("exit_code"), "timed_out": env.get("exit_code") == 124,
                    "reset": reset, "verdicts": verdicts,
                    "finished_at": os.path.getmtime(os.path.join(d, "env.json"))}
            _RUN_CACHE[rid] = info
        n = info["twin"]
        if n is not None and n not in out:
            out[n] = info
    return out


# ==============================================================================
# gz-transport taps: one Node per twin partition
# ==============================================================================

class _GzTap:
    """Latest /stats and robot motion of one twin. Callbacks only assign fields."""

    def __init__(self, n):
        from gz.transport13 import Node, NodeOptions, SubscribeOptions
        from gz.msgs10.world_stats_pb2 import WorldStatistics
        from gz.msgs10.model_pb2 import Model

        self.n = n
        self.rtf = None
        self.sim_time = None
        self.paused = None
        self.t_stats = 0.0
        self.ur_moving = False
        self.kawasaki_moving = False
        self.t_joints = 0.0

        opts = NodeOptions()
        opts.partition = f"twin{n}"
        self.node = Node(opts)
        self.node.subscribe(WorldStatistics, STATS_TOPIC, self._on_stats)
        sub = SubscribeOptions()
        sub.msgs_per_sec = JOINT_MSGS_PER_SEC
        self.node.subscribe(Model, JOINT_TOPIC, self._on_joints, sub)

    def _on_stats(self, msg):
        self.rtf = msg.real_time_factor
        self.sim_time = msg.sim_time.sec + msg.sim_time.nsec * 1e-9
        self.paused = msg.paused
        self.t_stats = time.monotonic()

    def _on_joints(self, msg):
        ur = kawasaki = False
        for j in msg.joint:
            if abs(j.axis1.velocity) <= MOVING_VEL:
                continue
            if j.name in UR_JOINTS:
                ur = True
            elif j.name in KAWASAKI_JOINTS:
                kawasaki = True
        self.ur_moving = ur
        self.kawasaki_moving = kawasaki
        self.t_joints = time.monotonic()

    def close(self):
        for topic in (STATS_TOPIC, JOINT_TOPIC):
            try:
                self.node.unsubscribe(topic)
            except Exception:
                pass


# ==============================================================================
# Monitor: assembles the status snapshot the tab polls
# ==============================================================================

class TwinMonitor:
    def __init__(self):
        self._taps = {}
        self._lock = threading.Lock()
        self._snapshot = {"twins": [], "summary": {}, "updated": 0}
        self._running = False
        self._gz_error = None
        self.pool = {"busy": False, "action": None, "rc": None, "output": "", "at": None}

    def start(self):
        if self._running:
            return
        self._running = True
        threading.Thread(target=self._loop, daemon=True, name="stlc-twin-monitor").start()

    def stop(self):
        self._running = False
        with self._lock:
            for tap in self._taps.values():
                tap.close()
            self._taps.clear()

    def snapshot(self):
        with self._lock:
            snap = dict(self._snapshot)
        snap["pool"] = dict(self.pool)
        snap["viewer"] = viewer.state()
        snap["guis"] = guis.state()
        snap["tests"] = batch.summary()
        return snap

    def twin_numbers(self):
        with self._lock:
            return [t["n"] for t in self._snapshot["twins"]]

    def _sync_taps(self, wanted):
        for n in list(self._taps):
            if n not in wanted:
                self._taps.pop(n).close()
        for n in wanted:
            if n not in self._taps:
                try:
                    self._taps[n] = _GzTap(n)
                    self._gz_error = None
                except Exception as e:  # gz python bindings missing or broken
                    self._gz_error = str(e)

    def _loop(self):
        while self._running:
            try:
                self._poll()
            except Exception as e:
                print(f"[stlc_twins] monitor error: {e}")
            time.sleep(POLL_PERIOD)

    def _poll(self):
        units = _systemd_twins()
        by_hand = {n: v for n, v in _hand_started_twins().items() if n not in units}
        tests = _running_tests()
        results = _last_results()
        numbers = sorted(set(units) | set(by_hand))
        now_mono = time.monotonic()

        with self._lock:
            self._sync_taps(numbers)
            rows = []
            for n in numbers:
                u = units.get(n) or by_hand[n]
                tap = self._taps.get(n)
                uptime = max(0.0, now_mono - u.get("since_mono", now_mono)) if u.get("since_mono") else None
                sim_alive = bool(tap and tap.t_stats and now_mono - tap.t_stats < STATS_STALE)
                if u.get("unit_state") == "deactivating":
                    state = "stopping"
                elif not sim_alive:
                    state = "starting" if uptime is not None and uptime < MIN_UPTIME else "no_sim"
                elif uptime is not None and uptime < MIN_UPTIME:
                    state = "starting"
                else:
                    state = "ready"
                joints_fresh = bool(tap and tap.t_joints and now_mono - tap.t_joints < STATS_STALE)
                rows.append({
                    "n": n,
                    "domain": 10 + n,
                    "managed": n in units,
                    "state": state,
                    "uptime_s": round(uptime) if uptime is not None else None,
                    "mem_mb": round(u["mem"] / 1048576) if u.get("mem") else None,
                    "rtf": round(tap.rtf, 3) if sim_alive and tap.rtf is not None else None,
                    "sim_time_s": round(tap.sim_time) if sim_alive and tap.sim_time is not None else None,
                    "paused": bool(tap.paused) if sim_alive else None,
                    "ur_moving": bool(tap.ur_moving) if joints_fresh else None,
                    "kawasaki_moving": bool(tap.kawasaki_moving) if joints_fresh else None,
                    "test": tests.get(n),
                    "last_result": results.get(n),
                    "sut": _twin_sut(n),
                })

            mem_avail = None
            try:
                with open("/proc/meminfo") as f:
                    m = re.search(r"MemAvailable:\s+(\d+)", f.read())
                    mem_avail = round(int(m.group(1)) / 1048576, 1) if m else None
            except OSError:
                pass
            self._snapshot = {
                "twins": rows,
                "summary": {
                    "total": len(rows),
                    "ready": sum(r["state"] == "ready" for r in rows),
                    "starting": sum(r["state"] == "starting" for r in rows),
                    "problem": sum(r["state"] == "no_sim" for r in rows),
                    "busy": sum(r["test"] is not None for r in rows),
                    "moving": sum(bool(r["ur_moving"] or r["kawasaki_moving"]) for r in rows),
                    "by_hand": sum(not r["managed"] for r in rows),
                    "mem_available_gb": mem_avail,
                },
                "gz_error": self._gz_error,
                "updated": time.time(),
            }

        # A view of a twin that is gone is closed.
        v = viewer.state()
        if v["twin"] is not None and v["twin"] not in numbers:
            viewer.stop(reason=f"twin {v['twin']} is no longer running")
        for g in guis.state()["open"]:
            if g["twin"] not in numbers:
                guis.close(g["twin"])

    # ---- pool control (twins.sh) ----------------------------------------------

    def pool_action(self, action, count=None):
        if self.pool["busy"]:
            return False, "another pool action is still running"
        if not os.path.exists(TWINS_SH):
            return False, f"{TWINS_SH} not found"
        if action == "start":
            cmd = [TWINS_SH, "start", str(int(count))]
        elif action == "stop":
            cmd = [TWINS_SH, "stop"]
            batch.stop()  # interrupt running tests cleanly before their twins go away
            viewer.stop(reason="pool stopped")
            guis.close()
        else:
            return False, f"unknown action {action}"
        self.pool.update(busy=True, action=action, rc=None, output="", at=time.time())

        def work():
            rc, out, err = _run(cmd, timeout=180)
            self.pool.update(busy=False, rc=rc, output=(out + err).strip(), at=time.time())
        threading.Thread(target=work, daemon=True, name="stlc-pool").start()
        return True, " ".join(cmd[1:])


# ==============================================================================
# Twin view: the web_camera image of one twin (gz-transport), and Gazebo GUI
# windows on the desktop taskbar
# ==============================================================================

def _display_env():
    """DISPLAY/XAUTHORITY: the dashboard's own, else the desktop session's (gnome-shell)."""
    env = {}
    if os.environ.get("DISPLAY"):
        env["DISPLAY"] = os.environ["DISPLAY"]
        if os.environ.get("XAUTHORITY"):
            env["XAUTHORITY"] = os.environ["XAUTHORITY"]
        return env
    uid = os.getuid()
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if os.stat(f"/proc/{pid}").st_uid != uid:
                continue
            with open(f"/proc/{pid}/comm") as f:
                if f.read().strip() not in ("gnome-shell", "Xwayland", "gnome-session-binary"):
                    continue
            with open(f"/proc/{pid}/environ", "rb") as f:
                for e in f.read().split(b"\0"):
                    k, _, v = e.decode(errors="replace").partition("=")
                    if k in ("DISPLAY", "XAUTHORITY") and v:
                        env[k] = v
            if "DISPLAY" in env:
                return env
        except OSError:
            continue
    return env


def _session_type():
    """x11 / wayland / None, from the desktop session the GUI windows go to."""
    if os.environ.get("XDG_SESSION_TYPE"):
        return os.environ["XDG_SESSION_TYPE"]
    rc, out, _ = _run(["loginctl", "list-sessions", "--no-legend"], timeout=5)
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] == os.environ.get("USER", ""):
            rc, t, _ = _run(["loginctl", "show-session", parts[0], "-p", "Type", "--value"], timeout=5)
            if t.strip() in ("x11", "wayland"):
                return t.strip()
    return None


def _descendants(pid):
    children = {}
    for p in os.listdir("/proc"):
        if not p.isdigit():
            continue
        try:
            with open(f"/proc/{p}/stat") as f:
                ppid = int(f.read().rsplit(")", 1)[1].split()[1])
            children.setdefault(ppid, []).append(int(p))
        except (OSError, ValueError, IndexError):
            continue
    out, stack = {pid}, [pid]
    while stack:
        for c in children.get(stack.pop(), []):
            if c not in out:
                out.add(c)
                stack.append(c)
    return out


def _find_gui_window(root_pid, env):
    """XID of the Gazebo GUI window owned by root_pid's process tree, or None."""
    rc, out, _ = _run(["xwininfo", "-root", "-tree"], timeout=5, env=env) if env else (-1, "", "")
    if rc != 0:
        return None
    pids = _descendants(root_pid)
    for m in re.finditer(r"^\s*(0x[0-9a-f]+) \"(Gazebo Sim|twin\d+ — Gazebo)\":", out, re.M):
        xid = m.group(1)
        rc, prop, _ = _run(["xprop", "-id", xid, "_NET_WM_PID"], timeout=5, env=env)
        pm = re.search(r"=\s*(\d+)", prop)
        if pm and int(pm.group(1)) in pids:
            return xid
    return None


_PLACEHOLDERS = {}


def _placeholder_jpeg(text):
    """A plain JPEG with a one-line message, sent while there is no real frame yet
    so the browser's MJPEG connection opens at once and shows what is happening."""
    if text in _PLACEHOLDERS:
        return _PLACEHOLDERS[text]
    try:
        import cv2
        import numpy as np
        img = np.full((420, 760, 3), 238, np.uint8)
        cv2.putText(img, text[:60], (30, 215), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (90, 90, 90), 2,
                    cv2.LINE_AA)
        ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        data = jpg.tobytes() if ok else None
    except Exception:
        data = None
    _PLACEHOLDERS[text] = data
    return data


class CameraViewer:
    """The fixed web_camera of one twin (/web_camera/image, 1920x1080 at 30 Hz in
    ifarlab.sdf), read in the twin's Gazebo partition with gz-transport, scaled
    down and served as MJPEG on /stream/twin_camera. One twin at a time; the
    subscription is dropped when nobody has pulled a frame for CAM_IDLE_CLOSE s
    (the camera renders only while it has a subscriber). The twin's own topic is
    only read, never changed."""

    def __init__(self):
        self._lock = threading.Lock()
        self._gen = 0
        self.twin = None
        self.status = "idle"      # idle | starting | streaming | error
        self.message = ""
        self._node = None
        self._frame = None
        self._frame_t = 0.0
        self._last_pull = 0.0
        self._last_encode = 0.0
        threading.Thread(target=self._idle_watch, daemon=True, name="stlc-cam-idle").start()

    def state(self):
        return {"twin": self.twin, "status": self.status, "message": self.message,
                "size": f"{CAM_WIDTH}x{CAM_HEIGHT}", "fps": CAM_FPS}

    def view(self, n):
        with self._lock:
            self._stop_locked()
            self._gen += 1
            gen = self._gen
            try:
                from gz.transport13 import Node, NodeOptions, SubscribeOptions
                from gz.msgs10.image_pb2 import Image
                opts = NodeOptions()
                opts.partition = f"twin{n}"
                node = Node(opts)
                sub = SubscribeOptions()
                sub.msgs_per_sec = max(1, int(round(CAM_FPS)))
                ok = node.subscribe(Image, CAM_TOPIC, lambda msg, g=gen: self._on_image(g, msg), sub)
            except Exception as e:  # gz python bindings missing or broken
                self.twin, self.status, self.message = n, "error", f"gz-transport: {e}"
                return False, self.message
            if not ok:
                self.twin, self.status, self.message = n, "error", f"cannot subscribe to {CAM_TOPIC}"
                return False, self.message
            self._node = node
            self.twin, self.status = n, "starting"
            self.message = f"waiting for the web camera of twin {n}"
            self._frame, self._frame_t = None, 0.0
            self._last_pull = time.monotonic()
        return True, self.message

    def stop(self, reason="closed"):
        with self._lock:
            self._stop_locked()
            self._gen += 1
            self.twin, self.status, self.message = None, "idle", reason

    def _stop_locked(self):
        if self._node is not None:
            try:
                self._node.unsubscribe(CAM_TOPIC)
            except Exception:
                pass
        self._node = None
        self._frame = None

    def _on_image(self, gen, msg):
        # gz-transport thread. Throttled to CAM_FPS by the subscription; encode only
        # what we keep (a 1920x1080 RGB frame is ~6 MB, its JPEG at 960x540 ~60 KB).
        now = time.monotonic()
        if gen != self._gen or now - self._last_encode < 0.8 / CAM_FPS:
            return
        self._last_encode = now
        try:
            import cv2
            import numpy as np
            img = np.frombuffer(msg.data, np.uint8)
            if img.size != msg.height * msg.width * 3:
                return
            img = img.reshape(msg.height, msg.width, 3)
            img = cv2.resize(img, (CAM_WIDTH, CAM_HEIGHT), interpolation=cv2.INTER_AREA)
            ok, jpg = cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR),
                                   [cv2.IMWRITE_JPEG_QUALITY, 75])
        except Exception as e:
            with self._lock:
                if gen == self._gen:
                    self.status, self.message = "error", f"image conversion failed: {e}"
            return
        if not ok:
            return
        with self._lock:
            if gen != self._gen:
                return
            self._frame, self._frame_t = jpg.tobytes(), now
            if self.status != "streaming":
                self.status, self.message = "streaming", f"twin {self.twin} web camera"

    def frames(self):
        with self._lock:
            gen = self._gen
        sent_t = 0.0
        sent_placeholder = 0.0
        while True:
            with self._lock:
                if gen != self._gen:
                    return
                self._last_pull = time.monotonic()
                frame, ft, msg = self._frame, self._frame_t, self.message
            if frame is not None and ft != sent_t:
                sent_t = ft
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n")
            elif frame is None and time.monotonic() - sent_placeholder > 1.0:
                ph = _placeholder_jpeg(msg or "waiting for the web camera")
                if ph:
                    sent_placeholder = time.monotonic()
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + ph + b"\r\n")
            time.sleep(1.0 / CAM_FPS / 2)

    def _idle_watch(self):
        while True:
            time.sleep(5)
            with self._lock:
                active = self.status in ("starting", "streaming")
                idle = time.monotonic() - self._last_pull
            if active and idle > CAM_IDLE_CLOSE:
                self.stop(reason=f"closed after {CAM_IDLE_CLOSE} s without a viewer")


class GuiWindows:
    """Gazebo GUI clients (`gz sim -g`) of chosen twins as ordinary desktop windows.
    Each opens minimized and named "twinN — Gazebo", so it waits on the taskbar
    until someone clicks it. Before opening, free RAM is checked (one GUI ~1.5 GB)
    and the number of open GUIs is limited (GUI_MAX). Minimizing and renaming need
    xdotool on an X11 session; without it the window opens normally."""

    def __init__(self):
        self._lock = threading.Lock()
        self.wins = {}     # n -> {"proc", "xid", "status", "message", "opened"}

    def state(self):
        with self._lock:
            self._reap_locked()
            return {"max": GUI_MAX, "open": [
                {"twin": n, "status": w["status"], "message": w["message"], "xid": w["xid"],
                 "pid": w["proc"].pid, "since": w["opened"]} for n, w in sorted(self.wins.items())]}

    def _reap_locked(self):
        for n in [n for n, w in self.wins.items() if w["proc"].poll() is not None]:
            self.wins.pop(n)

    def open(self, n):
        with self._lock:
            self._reap_locked()
            if n in self.wins:
                return True, f"the GUI of twin {n} is already open"
            if len(self.wins) >= GUI_MAX:
                return False, f"{len(self.wins)} GUI(s) already open (limit {GUI_MAX}); close one first"
            avail = _mem_available_gb()
            if avail is not None and avail < GUI_RAM_GB + GUI_RAM_RESERVE_GB:
                return False, (f"only {avail} GB RAM free; a Gazebo GUI needs ~{GUI_RAM_GB} GB "
                               f"(+{GUI_RAM_RESERVE_GB} GB kept free)")
            disp = _display_env()
            if "DISPLAY" not in disp:
                return False, "no X display found (run the dashboard from the desktop session)"
            env = dict(os.environ, **disp, GZ_PARTITION=f"twin{n}")
            # opencv-python (imported by app.py) points Qt at its own plugins; inherited,
            # these make the Gazebo GUI load cv2's xcb plugin and abort.
            for var in ("QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_FONTDIR"):
                if "cv2" in env.get(var, ""):
                    env.pop(var)
            try:
                os.makedirs(os.path.dirname(VIEW_LOG), exist_ok=True)
                with open(VIEW_LOG, "a") as log:
                    log.write(f"\n==== {time.ctime()} GUI twin {n} DISPLAY={env.get('DISPLAY')}\n")
                    log.flush()
                    proc = subprocess.Popen(["gz", "sim", "-g"], env=env, stdout=log, stderr=log,
                                            stdin=subprocess.DEVNULL, start_new_session=True)
            except OSError as e:
                return False, f"cannot start gz sim -g: {e}"
            self.wins[n] = {"proc": proc, "xid": None, "status": "starting", "opened": time.time(),
                            "message": f"opening the Gazebo GUI of twin {n}"}
        threading.Thread(target=self._arrange, args=(n, proc, env), daemon=True,
                         name=f"stlc-gui-{n}").start()
        return True, f"opening the Gazebo GUI of twin {n} (it goes to the taskbar)"

    def _arrange(self, n, proc, env):
        """Find the window, rename it and minimize it to the taskbar."""
        xdotool = shutil.which("xdotool")
        session = _session_type()
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and proc.poll() is None:
            xid = _find_gui_window(proc.pid, env)
            if xid:
                break
            time.sleep(0.5)
        else:
            self._set(n, proc, status="error" if proc.poll() is not None else "open",
                      message="the Gazebo GUI exited (see ~/.ros/twins/gui_viewer.log)"
                      if proc.poll() is not None else "window not found; left as is")
            return
        title = f"twin{n} — Gazebo"
        if not xdotool or session != "x11":
            self._set(n, proc, xid=xid, status="open",
                      message=("xdotool not installed" if not xdotool else f"{session} session")
                      + ": window opened as is (not minimized/renamed)")
            return
        # The GUI sets its title while starting; set ours and minimize, then check
        # once more after the GUI has settled.
        # Title as UTF8_STRING (xdotool writes STRING, which shows "—" garbled on the taskbar).
        for _ in range(3):
            for prop in ("_NET_WM_NAME", "WM_NAME", "_NET_WM_ICON_NAME"):
                _run(["xprop", "-id", xid, "-f", prop, "8u", "-set", prop, title], timeout=5, env=env)
            _run([xdotool, "windowminimize", xid], timeout=5, env=env)
            time.sleep(2)
        self._set(n, proc, xid=xid, status="minimized", message=f"on the taskbar as \"{title}\"")

    def _set(self, n, proc, **kw):
        with self._lock:
            w = self.wins.get(n)
            if w is not None and w["proc"] is proc:
                w.update(kw)

    def show(self, n):
        with self._lock:
            w = self.wins.get(n)
        xdotool = shutil.which("xdotool")
        if w is None or not w["xid"]:
            return False, f"no GUI window of twin {n}"
        if not xdotool:
            return False, "xdotool not installed"
        _run([xdotool, "windowactivate", w["xid"]], timeout=5, env=_display_env())
        return True, f"twin {n} GUI raised"

    def close(self, n=None):
        with self._lock:
            targets = [n] if n is not None else list(self.wins)
            procs = [self.wins.pop(k)["proc"] for k in targets if k in self.wins]
        for proc in procs:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGINT)
                except OSError:
                    pass
        for proc in procs:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
        return True, "closed"


def _mem_available_gb():
    try:
        with open("/proc/meminfo") as f:
            m = re.search(r"MemAvailable:\s+(\d+)", f.read())
            return round(int(m.group(1)) / 1048576, 1) if m else None
    except OSError:
        return None


# ==============================================================================
# Test runs: send STLC test files to the pool the way STLC Manager does
# ==============================================================================

RC_TEXT = {0: "passed", 1: "tests failed", 2: "collection error", 3: "no free twin",
           5: "no tests", 64: "bad call", 65: "rejected at admission", 124: "timed out",
           130: "interrupted"}


class TestBatch:
    """Runs a batch of ~/stlc_runs test files (exec-*.py, and <submission_id>__*.py
    with their manifest) through run_test.sh, as many at
    once as there are ready twins -- exactly what STLC Manager does over SSH, so
    run_test.sh picks the free twin, holds its lock and resets the robot after.

    Stopping: queued files are dropped; a running test gets SIGINT through
    `docker kill --signal=SIGINT <container>` (the harness passes it to the test,
    then resets the robot and run_test.sh ends normally). Signalling run_test.sh
    itself would kill its `tee` and leave the container running unattended."""

    MAX_RESULTS = 500

    def __init__(self):
        self._lock = threading.Lock()
        self.status = "idle"          # idle | preparing | running | stopping | done | error
        self.message = ""
        self.items = []               # dicts, in run order
        self.started_at = None
        self.finished_at = None
        self.concurrency = 0
        self._procs = {}              # index -> Popen
        self._queue = []

    # ---- public ----------------------------------------------------------------

    def summary(self):
        with self._lock:
            items = [dict(i) for i in self.items]
            st = {
                "status": self.status, "message": self.message,
                "started_at": self.started_at, "finished_at": self.finished_at,
                "concurrency": self.concurrency, "total": len(items),
                "queued": sum(i["state"] == "queued" for i in items),
                "running": sum(i["state"] == "running" for i in items),
                "done": sum(i["state"] in ("done", "skipped") for i in items),
                "passed": sum(i.get("rc") == 0 for i in items),
                "failed": sum(i["state"] == "done" and i.get("rc") not in (0, 130, None) for i in items),
                "interrupted": sum(i.get("rc") == 130 for i in items),
            }
        now = time.time()
        for i in items:
            if i["state"] == "running" and i.get("started"):
                i["elapsed_s"] = round(now - i["started"])
        st["items"] = items[-self.MAX_RESULTS:]
        return st

    def start(self, count, order, validated_only, concurrency):
        with self._lock:
            if self.status in ("preparing", "running", "stopping"):
                return False, "a test batch is already running"
            if concurrency < 1:
                return False, "no ready twin: start the pool first and wait until twins are READY"
            self.status, self.message = "preparing", "selecting test files"
            self.items, self._procs, self._queue = [], {}, []
            self.started_at, self.finished_at = time.time(), None
            self.concurrency = concurrency
        threading.Thread(target=self._run, args=(count, order, validated_only, concurrency),
                         daemon=True, name="stlc-test-batch").start()
        return True, f"preparing {count} test(s) on {concurrency} twin(s)"

    def stop(self):
        with self._lock:
            if self.status not in ("preparing", "running"):
                return False, "no test batch is running"
            self.status, self.message = "stopping", "stopping: running tests are interrupted and their robots reset"
            for i in self.items:
                if i["state"] == "queued":
                    i["state"], i["result"] = "skipped", "not run (stopped)"
            self._queue = []
            running = [(idx, self._procs.get(idx), i.get("container")) for idx, i in enumerate(self.items)
                       if i["state"] == "running"]
        for idx, proc, container in running:
            if container:
                _run(["docker", "kill", "--signal=SIGINT", container], timeout=10)
            elif proc is not None and proc.poll() is None:
                # Still waiting for a free twin: no container, nothing to reset.
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except OSError:
                    pass
        return True, "stopping"

    # ---- internals ----------------------------------------------------------------

    @staticmethod
    def _select(count, order, validated_only):
        files = glob.glob(os.path.join(STLC_RUNS, "exec-*.py")) + \
            [f for f in glob.glob(os.path.join(STLC_RUNS, "S-*__*.py"))
             if os.path.exists(f[:-3] + ".manifest.json")]
        files.sort(key=lambda f: os.path.getmtime(f), reverse=True)
        if order == "random":
            import random
            random.shuffle(files)
        picked, rejected = [], 0
        for f in files:
            if len(picked) >= count:
                break
            if validated_only and os.path.exists(VALIDATOR):
                rc, _, _ = _run(["python3", VALIDATOR, f], timeout=20)
                if rc != 0:
                    rejected += 1
                    continue
            picked.append(f)
        return picked, rejected, len(files)

    def _run(self, count, order, validated_only, concurrency):
        picked, rejected, available = self._select(count, order, validated_only)
        with self._lock:
            if self.status == "stopping":
                self.status, self.message, self.finished_at = "done", "stopped before start", time.time()
                return
            if not picked:
                self.status = "error"
                self.message = (f"no test file to run ({available} in {STLC_RUNS}"
                                + (f", {rejected} rejected by the validator)" if validated_only else ")"))
                self.finished_at = time.time()
                return
            self.items = [{"file": os.path.basename(f), "path": f, "state": "queued", "twin": None,
                           "container": None, "rc": None, "result": "", "reset": None,
                           "run_id": None, "run_ids": [], "verdicts": [], "started": None, "duration_s": None}
                          for f in picked]
            self._queue = list(range(len(picked)))
            self.status = "running"
            note = f", {rejected} skipped by the validator" if validated_only and rejected else ""
            self.message = f"{len(picked)} test(s) on up to {concurrency} twin(s) at once{note}"

        workers = [threading.Thread(target=self._worker, daemon=True, name=f"stlc-test-{k}")
                   for k in range(min(concurrency, len(picked)))]
        for w in workers:
            w.start()
        for w in workers:
            w.join()
        with self._lock:
            stopped = self.status == "stopping"
            self.status = "done"
            self.finished_at = time.time()
            n = len(self.items)
            ok = sum(i.get("rc") == 0 for i in self.items)
            self.message = (f"{'stopped' if stopped else 'finished'}: {ok}/{n} passed in "
                            f"{round(self.finished_at - self.started_at)} s")

    def _worker(self):
        while True:
            with self._lock:
                if not self._queue or self.status == "stopping":
                    return
                idx = self._queue.pop(0)
                item = self.items[idx]
                item["state"], item["started"] = "running", time.time()
                try:
                    proc = subprocess.Popen([RUN_TEST_SH, item["path"]], stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                            text=True, errors="replace", start_new_session=True)
                except OSError as e:
                    item.update(state="done", rc=-1, result=f"cannot run run_test.sh: {e}",
                                duration_s=0)
                    continue
                self._procs[idx] = proc
            for line in proc.stdout:
                if line.startswith("[harness] twin=") or line.startswith("[harness] run="):
                    m = re.search(r"twin=(\d+).*container=(\S+)", line)
                    r = re.search(r"run=(R-\d{8}-\d{4})", line)
                    if m:
                        with self._lock:
                            # One file = one run per test case (decision 10): the twin and
                            # container shown are the current run's; run_ids lists them all.
                            item["twin"], item["container"] = int(m.group(1)), m.group(2)
                            if r and r.group(1) not in item["run_ids"]:
                                item["run_ids"].append(r.group(1))
                            item["run_id"] = ", ".join(item["run_ids"]) or None
                        # Stop pressed while this test was still waiting for a twin.
                        if self.status == "stopping":
                            _run(["docker", "kill", "--signal=SIGINT", m.group(2)], timeout=10)
                elif line.startswith("[harness] verdict "):
                    m = re.match(r"\[harness\] verdict (\S+) \S+: (\S+)", line)
                    if m:
                        with self._lock:
                            item["verdicts"].append({"test_case_id": m.group(1), "verdict": m.group(2)})
                elif line.startswith("[harness] submission ") and " already received " in line:
                    ids = re.findall(r"R-\d{8}-\d{4}", line.split("queued again:")[0])
                    again = "queued again: nothing" not in line
                    with self._lock:
                        item["run_ids"] = ids
                        item["run_id"] = ", ".join(ids) or None
                        item["duplicate"] = not again
                elif line.startswith("[harness] reset: status="):
                    m = re.match(r"\[harness\] reset: status=(\w+)", line)
                    with self._lock:
                        item["reset"] = m.group(1) if m else None
            rc = proc.wait()
            with self._lock:
                self._procs.pop(idx, None)
                item["state"], item["rc"] = "done", rc
                item["duration_s"] = round(time.time() - item["started"])
                item["result"] = RC_TEXT.get(rc, f"exit {rc}")
                if item.get("duplicate"):
                    item["result"] = "already received (%s)" % item["run_id"]
                if len(self.items) > self.MAX_RESULTS * 2:
                    self.items = self.items[-self.MAX_RESULTS:]


def _twin_sut(n):
    """What twin N runs (written by twin_start.sh): SUT version and coverage mode, or None."""
    p = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "stlc", "twin%d.json" % n)
    try:
        with open(p) as f:
            st = json.load(f)
    except (OSError, ValueError):
        return None
    return {"version": st.get("sut_version") or "workspace", "coverage": bool(st.get("coverage_dir"))}


monitor = TwinMonitor()
viewer = CameraViewer()
guis = GuiWindows()
batch = TestBatch()


def start():
    monitor.start()


def shutdown():
    batch.stop()
    viewer.stop(reason="dashboard shutting down")
    guis.close()
    monitor.stop()


# ==============================================================================
# Routes
# ==============================================================================

@bp.route("/api/stlc/twins")
def api_twins():
    return jsonify(monitor.snapshot())


@bp.route("/api/stlc/pool", methods=["POST"])
def api_pool():
    body = request.get_json(silent=True) or {}
    action = body.get("action")
    count = body.get("count", 16)
    if action == "start":
        try:
            count = int(count)
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "count must be a number"}), 400
        if not 1 <= count <= 50:
            return jsonify({"ok": False, "error": "count must be 1..50"}), 400
    ok, msg = monitor.pool_action(action, count)
    return jsonify({"ok": ok, "message" if ok else "error": msg}), (202 if ok else 409)


@bp.route("/api/stlc/view", methods=["POST"])
def api_view():
    body = request.get_json(silent=True) or {}
    twin = body.get("twin")
    if twin is None:
        viewer.stop(reason="closed")
        return jsonify({"ok": True, "viewer": viewer.state()})
    try:
        twin = int(twin)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "twin must be a number"}), 400
    if twin not in monitor.twin_numbers() and twin not in _systemd_twins() \
            and twin not in _hand_started_twins():
        return jsonify({"ok": False, "error": f"twin {twin} is not running"}), 409
    ok, msg = viewer.view(twin)
    return jsonify({"ok": ok, "message" if ok else "error": msg, "viewer": viewer.state()}), (200 if ok else 500)


@bp.route("/api/stlc/tests", methods=["POST"])
def api_tests():
    body = request.get_json(silent=True) or {}
    action = body.get("action")
    if action == "stop":
        ok, msg = batch.stop()
        return jsonify({"ok": ok, "message" if ok else "error": msg}), (200 if ok else 409)
    if action != "start":
        return jsonify({"ok": False, "error": "action must be start or stop"}), 400
    try:
        count = int(body.get("count", 16))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "count must be a number"}), 400
    if not 1 <= count <= 500:
        return jsonify({"ok": False, "error": "count must be 1..500"}), 400
    order = body.get("order", "newest")
    if order not in ("newest", "random"):
        return jsonify({"ok": False, "error": "order must be newest or random"}), 400
    ready = sum(t["state"] == "ready" and t["managed"] for t in monitor.snapshot()["twins"])
    ok, msg = batch.start(count, order, bool(body.get("validated_only", True)), ready)
    return jsonify({"ok": ok, "message" if ok else "error": msg}), (202 if ok else 409)


@bp.route("/api/stlc/gui", methods=["POST"])
def api_gui():
    """{"twin": N, "action": "open"|"show"|"close"} -- Gazebo GUI windows on the taskbar."""
    body = request.get_json(silent=True) or {}
    action = body.get("action", "open")
    try:
        twin = int(body.get("twin"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "twin must be a number"}), 400
    if action == "open":
        if twin not in monitor.twin_numbers() and twin not in _systemd_twins():
            return jsonify({"ok": False, "error": f"twin {twin} is not running"}), 409
        ok, msg = guis.open(twin)
    elif action == "show":
        ok, msg = guis.show(twin)
    elif action == "close":
        ok, msg = guis.close(twin)
    else:
        return jsonify({"ok": False, "error": "action must be open, show or close"}), 400
    return jsonify({"ok": ok, "message" if ok else "error": msg, "guis": guis.state()}), (200 if ok else 409)


@bp.route("/stream/twin_camera")
def stream_twin_camera():
    return Response(viewer.frames(), mimetype="multipart/x-mixed-replace; boundary=frame")
