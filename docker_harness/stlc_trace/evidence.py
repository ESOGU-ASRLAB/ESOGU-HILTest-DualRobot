"""Starts and stops the evidence recorders of one run, outside the test container.

  * ros2 bag record (MCAP) of the configured topics in the twin's domain
  * collision_monitor.py (MoveIt /sim/check_state_validity)
  * gz_stats_recorder.py (Gazebo /world/ifarlab/stats in partition twinN: RTF)

Both run in their own process group with ROS_DOMAIN_ID = 10 + twin, so the test
code in the container cannot reach or change them. Their PIDs are kept in
<work>/recorders.json; stop() ends them with SIGINT (the bag is closed cleanly),
then SIGTERM / SIGKILL if they hang, and reports what is missing.
"""
import glob
import json
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def ros_env(twin):
    env = dict(os.environ)
    env["ROS_DOMAIN_ID"] = str(10 + int(twin))
    env["FASTDDS_BUILTIN_TRANSPORTS"] = "UDPv4"
    env.pop("ROS_LOCALHOST_ONLY", None)
    return env


def storage_available(storage):
    if storage == "sqlite3":
        return True
    prefix = os.environ.get("AMENT_PREFIX_PATH", "/opt/ros/humble").split(":")
    return any(glob.glob(os.path.join(p, "lib", "librosbag2_storage_%s*.so" % storage)) for p in prefix)


def start(work, twin, cfg):
    rec = cfg["recording"]
    storage = rec["storage"]
    problems = []
    if not storage_available(storage):
        problems.append("rosbag2 storage plugin '%s' not installed" % storage)
    env = ros_env(twin)
    procs = {}
    bag_dir = os.path.join(work, "bag")
    if not problems:
        bag_log = open(os.path.join(work, "recorder.log"), "ab")
        cmd = ["ros2", "bag", "record", "-s", storage, "-o", bag_dir, "--include-hidden-topics",
               "--max-cache-size", str(50 * 1024 * 1024)] + list(rec["topics"])
        p = subprocess.Popen(cmd, env=env, stdout=bag_log, stderr=subprocess.STDOUT, start_new_session=True)
        procs["recorder"] = p.pid
    mon_log = open(os.path.join(work, "collision_monitor.log"), "ab")
    m = subprocess.Popen([sys.executable, os.path.join(HERE, "collision_monitor.py"),
                          "--out", os.path.join(work, "collisions.jsonl"),
                          "--hz", str(cfg["collision_monitor_hz"])],
                         env=env, stdout=mon_log, stderr=subprocess.STDOUT, start_new_session=True)
    procs["collision_monitor"] = m.pid
    gz_env = dict(env, GZ_PARTITION="twin%d" % int(twin))
    gz_log = open(os.path.join(work, "gz_stats_recorder.log"), "ab")
    g = subprocess.Popen([sys.executable, os.path.join(HERE, "gz_stats_recorder.py"),
                          "--out", os.path.join(work, "gz_stats.jsonl")],
                         env=gz_env, stdout=gz_log, stderr=subprocess.STDOUT, start_new_session=True)
    procs["gz_stats_recorder"] = g.pid
    state = {"twin": int(twin), "storage": storage, "procs": procs, "started_wall": time.time(),
             "problems": problems}

    # Ready = the recorder subscribed to joint_states and /clock, and the monitor
    # got its first answer. Otherwise the run still goes on, with the problem noted.
    deadline = time.time() + rec["start_timeout_s"]
    want = {"/sim/joint_states", "/clock"}
    rec_ready = "recorder" not in procs
    mon_ready = False
    gz_ready = False
    while time.time() < deadline and not (rec_ready and mon_ready and gz_ready):
        if not gz_ready:
            try:
                gz_ready = os.path.getsize(os.path.join(work, "gz_stats.jsonl")) > 0
            except OSError:
                pass
        if not rec_ready:
            try:
                txt = open(os.path.join(work, "recorder.log"), errors="replace").read()
                rec_ready = all("Subscribed to topic '%s'" % t in txt for t in want)
            except OSError:
                pass
        if not mon_ready:
            try:
                with open(os.path.join(work, "collisions.jsonl")) as f:
                    mon_ready = any('"ok": true' in line for line in f)
            except OSError:
                pass
        time.sleep(0.2)
    if not rec_ready:
        state["problems"].append("recorder not subscribed to /sim/joint_states and /clock within %ds"
                                 % rec["start_timeout_s"])
    if not gz_ready:
        state["problems"].append("no Gazebo /world/ifarlab/stats within %ds" % rec["start_timeout_s"])
    if not mon_ready:
        state["problems"].append("collision monitor got no answer from /sim/check_state_validity within %ds"
                                 % rec["start_timeout_s"])
    state["ready_wall"] = time.time()
    with open(os.path.join(work, "recorders.json"), "w") as f:
        json.dump(state, f, indent=1)
    return state


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _stop(pid, timeout):
    try:
        pgid = os.getpgid(pid)
    except ProcessLookupError:
        return "already exited"
    for sig, wait in ((signal.SIGINT, timeout), (signal.SIGTERM, 5), (signal.SIGKILL, 2)):
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            return "stopped"
        t0 = time.time()
        while time.time() - t0 < wait:
            if not _alive(pid):
                try:
                    os.waitpid(pid, os.WNOHANG)
                except ChildProcessError:
                    pass
                return "stopped" if sig == signal.SIGINT else "stopped with %s" % sig.name
            time.sleep(0.1)
    return "did not stop"


def stop(work, cfg):
    """Stops both recorders. Returns (bag_file or None, problems)."""
    path = os.path.join(work, "recorders.json")
    if not os.path.exists(path):
        return None, ["evidence recorders were never started"]
    with open(path) as f:
        state = json.load(f)
    problems = list(state.get("problems", []))
    for name, pid in state["procs"].items():
        how = _stop(pid, cfg["recording"]["stop_timeout_s"])
        if how == "already exited":
            problems.append("%s had exited before the end of the run" % name)
        elif how != "stopped":
            problems.append("%s %s" % (name, how))
    bag_dir = os.path.join(work, "bag")
    ext = "mcap" if state["storage"] == "mcap" else "db3"
    files = sorted(glob.glob(os.path.join(bag_dir, "*." + ext)))
    if not files:
        if "recorder" in state["procs"]:
            problems.append("no %s file written" % ext)
        return None, problems
    if len(files) > 1:
        problems.append("recording split into %d files; only the first is kept" % len(files))
    if not os.path.exists(os.path.join(bag_dir, "metadata.yaml")):
        problems.append("recording not closed cleanly (no metadata.yaml)")
    return files[0], problems
