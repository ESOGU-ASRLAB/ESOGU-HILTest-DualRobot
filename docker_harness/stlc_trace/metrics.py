"""metrics.json from the robot evidence of one run.

Sources (all recorded outside the test container):
  robot.mcap          /sim/joint_states, controller_state, /sim/motion_plan_request,
                      /sim/display_planned_path, action status topics, /rosout, /clock
  collisions.jsonl    answers of /sim/check_state_validity (collision_monitor.py)
  harness.log         the [harness] reset: line (reset_status, scene cleanup)
  timing.json         start/end of every test (cuts the recording into test-case windows)
  robot_capabilities.json  joint position / velocity / acceleration limits

Every measurement: metric, value, unit, source, test_case_id, clock (sim | wall), run_id,
status. Anything that cannot be measured is value null + status "unavailable", never 0.
One run = one test case (decision 10): every record carries the run's test_case_id
(null only for a legacy run without manifest, measured over the whole session).

Clock (decision 16): durations are measured in SIM time; the wall-clock value of the same
duration is a second record with clock "wall" (the verdict uses sim unless a criterion
says wall). Sim time = the header stamp of /sim/joint_states (sim time) and, to map a
wall instant (window edges, plan/request receive times) to sim time, Gazebo's
/world/ifarlab/stats (gz_stats.jsonl: wall, sim pairs); ROS /clock only if the Gazebo
statistics are missing (2026-11-23 decision; the source is in metrics.json
sim_clock_source).

Definitions (window = the test case's [start, end] from timing.json, wall clock):
  trajectory_duration_s   first to last sample in which a UR joint moves
                          (|v| > 0.01 rad/s, rail > 0.005 m/s; pauses < 0.3 s bridged)
  trajectory_planned_s    sum of the planned durations (/sim/display_planned_path)
  test_duration_s         end - start of the test (setup + call + teardown)
  max_velocity_ratio      max over joints of |v| / max_velocity (contract)
  max_acceleration_ratio  max over joints of |dv/dt| / max_acceleration (contract),
                          velocity sampled at 50 Hz
  path_length             sum of |dq| of the six revolute UR joints (rad), 50 Hz
  rail_path_length_m      the same for the rail (m)
  position_limit_violation_count  episodes with a joint outside its contract range (+1e-3)
  final_joint_error_rad   max |q_end - target| of the revolute joints; target = joint
                          goal of the last /sim/motion_plan_request in the window, else the
                          last point of the last planned trajectory; q_end = last sample
  final_rail_error_m      the same for the rail (only if the goal constrains the rail)
  tracking_error_rad      max |error| of the trajectory controller (revolute joints)
  planning_time_s         from the last /sim/motion_plan_request to its planned
                          trajectory (or to the planning-failure log line)
  moveit_error_code       MoveItErrorCodes value of the last plan (1 success)
  rejection_reason        not_rejected | joint_limit | planning_timeout | planning_failed |
                          goal_in_collision | start_in_collision | invalid_request | unknown
  collision_count         number of valid -> in-collision transitions seen by the monitor
  rtf_min                 min over 2 s windows of d(sim time)/d(wall time) over the test session,
                          from Gazebo's /world/ifarlab/stats (gz_stats.jsonl); the recorded
                          ROS /clock only if the Gazebo statistics are missing
  tc_start_s, tc_end_s    the window edges in sim time (decision 19)
  scene_clean             false when the test left planning-scene objects (reset tiers
                          cleanupN) or the robot was in collision at the end of the test
                          window (last MoveIt check); null when neither is known
  reset_status, reset_ok, env_fingerprint
"""
import json
import math
import os
import re

EXTRACTOR_VERSION = "2.0.0"

UR = ["sim_ur10e_base_to_robot_mount", "sim_ur10e_shoulder_pan_joint", "sim_ur10e_shoulder_lift_joint",
      "sim_ur10e_elbow_joint", "sim_ur10e_wrist_1_joint", "sim_ur10e_wrist_2_joint", "sim_ur10e_wrist_3_joint"]
RAIL = UR[0]
REVOLUTE = UR[1:]
MOVE_EPS = {j: (0.005 if j == RAIL else 0.01) for j in UR}
BRIDGE_S = 0.3

ERROR_CODES = {"SUCCESS": 1, "FAILURE": 99999, "PLANNING_FAILED": -1, "INVALID_MOTION_PLAN": -2,
               "MOTION_PLAN_INVALIDATED_BY_ENVIRONMENT_CHANGE": -3, "CONTROL_FAILED": -4,
               "UNABLE_TO_AQUIRE_SENSOR_DATA": -5, "TIMED_OUT": -6, "PREEMPTED": -7,
               "START_STATE_IN_COLLISION": -10, "START_STATE_VIOLATES_PATH_CONSTRAINTS": -11,
               "START_STATE_INVALID": -26, "GOAL_IN_COLLISION": -12, "GOAL_VIOLATES_PATH_CONSTRAINTS": -13,
               "GOAL_CONSTRAINTS_VIOLATED": -14, "GOAL_STATE_INVALID": -27, "UNRECOGNIZED_GOAL_TYPE": -28,
               "INVALID_GROUP_NAME": -15, "INVALID_GOAL_CONSTRAINTS": -16, "INVALID_ROBOT_STATE": -17,
               "INVALID_LINK_NAME": -18, "INVALID_OBJECT_NAME": -19, "FRAME_TRANSFORM_FAILURE": -21,
               "COLLISION_CHECKING_UNAVAILABLE": -22, "ROBOT_STATE_STALE": -23, "SENSOR_INFO_STALE": -24,
               "COMMUNICATION_FAILURE": -25, "CRASH": -29, "ABORT": -30, "NO_IK_SOLUTION": -31}
PLAN_FAIL_RE = re.compile(r"Planning failed! Error code: ([A-Z_]+)")


def _t(stamp):
    return stamp.sec + stamp.nanosec * 1e-9


# --------------------------------------------------------------------------- reading

class Evidence:
    """Everything read from the recording, with wall-clock receive times (s)."""

    def __init__(self):
        self.js = []          # (t, {joint: pos}, {joint: vel}, header stamp = sim time)
        self.clock = []       # (t, sim)
        self.plans = []       # (t, duration_s, {joint: final pos})
        self.requests = []    # (t, {joint: target}, max_velocity_scaling)
        self.ctrl = []        # (t, max |error| revolute)
        self.rosout = []      # (t, level, name, msg)
        self.exec_status = []  # (t, topic, [status])
        self.collisions = []  # monitor records
        self.gz_stats = []    # (wall, sim) from gz_stats.jsonl
        self.read_errors = []


def read_bag(path, storage_id, ev=None):
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message
    ev = ev or Evidence()
    r = rosbag2_py.SequentialReader()
    r.open(rosbag2_py.StorageOptions(uri=path, storage_id=storage_id),
           rosbag2_py.ConverterOptions("cdr", "cdr"))
    types = {t.name: t.type for t in r.get_all_topics_and_types()}
    cls = {}

    def msg(topic, data):
        if topic not in cls:
            cls[topic] = get_message(types[topic])
        return deserialize_message(data, cls[topic])

    while r.has_next():
        try:
            topic, data, tns = r.read_next()
        except Exception as e:  # noqa: BLE001  (truncated file)
            ev.read_errors.append(str(e))
            break
        t = tns * 1e-9
        if topic == "/sim/joint_states":
            m = msg(topic, data)
            idx = {n: i for i, n in enumerate(m.name)}
            if all(j in idx for j in UR):
                pos = {j: m.position[idx[j]] for j in UR}
                vel = {j: m.velocity[idx[j]] for j in UR} if len(m.velocity) == len(m.name) else None
                ev.js.append((t, pos, vel, _t(m.header.stamp)))
        elif topic == "/clock":
            ev.clock.append((t, _t(msg(topic, data).clock)))
        elif topic == "/sim/display_planned_path":
            m = msg(topic, data)
            for traj in m.trajectory:
                jt = traj.joint_trajectory
                if jt.points:
                    last = jt.points[-1]
                    ev.plans.append((t, _t(last.time_from_start), dict(zip(jt.joint_names, last.positions))))
        elif topic == "/sim/motion_plan_request":
            m = msg(topic, data)
            target = {}
            for g in m.goal_constraints:
                for c in g.joint_constraints:
                    target[c.joint_name] = c.position
            ev.requests.append((t, target, m.max_velocity_scaling_factor))
        elif topic == "/sim/sim_scaled_joint_trajectory_controller/controller_state":
            m = msg(topic, data)
            names = list(m.joint_names)
            err = [abs(e) for n, e in zip(names, m.error.positions) if n in REVOLUTE]
            ev.ctrl.append((t, max(err) if err else 0.0))
        elif topic == "/rosout":
            m = msg(topic, data)
            ev.rosout.append((t, m.level, m.name, m.msg))
        elif topic.endswith("/_action/status"):
            m = msg(topic, data)
            ev.exec_status.append((t, topic, [s.status for s in m.status_list]))
    return ev


def read_collisions(path, ev):
    if not os.path.exists(path):
        return ev
    with open(path) as f:
        for line in f:
            try:
                ev.collisions.append(json.loads(line))
            except ValueError:
                ev.read_errors.append("collisions.jsonl: bad line")
    return ev


def read_gz_stats(path, ev):
    if not os.path.exists(path):
        return ev
    with open(path) as f:
        for line in f:
            try:
                r = json.loads(line)
                ev.gz_stats.append((r["wall"], r["sim"]))
            except (ValueError, KeyError):
                ev.read_errors.append("gz_stats.jsonl: bad line")
    return ev


def parse_reset(log_text):
    """(status, tiers) of the last '[harness] reset:' line, or (None, None)."""
    status = tiers = None
    for line in log_text.splitlines():
        m = re.match(r"^\[harness\] reset: status=(\S+)(?: tiers=(\S+))?", line)
        if m:
            status, tiers = m.group(1), m.group(2)
    return status, tiers


def scene_clean_from_tiers(status, tiers):
    """True / False / None (unknown) from the reset tiers: 'cleanupN' = the test left
    N objects in the planning scene; cleanup_failed / no_snapshot = unknown."""
    if status is None or tiers is None:
        return None
    parts = tiers.split(",")
    if any(p in ("cleanup_failed", "no_snapshot") for p in parts):
        return None
    return not any(re.match(r"^cleanup\d+$", p) for p in parts)


# --------------------------------------------------------------------------- sim clock

class SimClock:
    """wall -> sim time from (wall, sim) samples: Gazebo stats first, ROS /clock as fallback."""

    def __init__(self, ev):
        if ev.gz_stats:
            self.samples, self.source = sorted(ev.gz_stats), "gz:/world/ifarlab/stats"
        elif ev.clock:
            self.samples, self.source = sorted(ev.clock), "ros:/clock"
        else:
            self.samples, self.source = [], None

    def at(self, wall, max_gap=2.0):
        s = self.samples
        if not s or wall < s[0][0] - max_gap or wall > s[-1][0] + max_gap:
            return None
        import bisect
        i = bisect.bisect_left(s, (wall, -1e18))
        if i <= 0:
            (w0, s0), (w1, s1) = s[0], s[min(1, len(s) - 1)]
        elif i >= len(s):
            (w0, s0), (w1, s1) = s[max(len(s) - 2, 0)], s[-1]
        else:
            (w0, s0), (w1, s1) = s[i - 1], s[i]
        if w1 - w0 < 1e-9:
            return s0
        return s0 + (wall - w0) * (s1 - s0) / (w1 - w0)

    def span(self, a, b):
        sa, sb = self.at(a), self.at(b)
        return (sb - sa) if sa is not None and sb is not None else None


# --------------------------------------------------------------------------- measuring

def _window(seq, a, b, key=lambda x: x[0]):
    return [x for x in seq if a <= key(x) <= b]


def _ratio_limits(caps):
    lim = {}
    for it in caps["limits"]["joints"]["items"]:
        lim[it["name"]] = it
    return lim


def motion_segments(js):
    segs = []
    last = None
    for t, _, vel, _s in js:
        if vel is None:
            continue
        if any(abs(vel[j]) > MOVE_EPS[j] for j in UR):
            if last is None or t - last > BRIDGE_S:
                segs.append([t, t])
            segs[-1][1] = t
            last = t
    return segs


def rtf_min(clock, a=None, b=None, span=2.0, min_span=1.0):
    c = clock if a is None else _window(clock, a, b)
    vals, i = [], 0
    for k in range(len(c)):
        while c[k][0] - c[i][0] > span:
            i += 1
        dt = c[k][0] - c[i][0]
        if dt >= min_span:
            vals.append((c[k][1] - c[i][1]) / dt)
    return min(vals) if vals else None


# --------------------------------------------------------------------------- sim clock

class SimClock:
    """wall -> sim time from (wall, sim) samples: Gazebo stats first, ROS /clock as fallback."""

    def __init__(self, ev):
        if ev.gz_stats:
            self.samples, self.source = sorted(ev.gz_stats), "gz:/world/ifarlab/stats"
        elif ev.clock:
            self.samples, self.source = sorted(ev.clock), "ros:/clock"
        else:
            self.samples, self.source = [], None

    def at(self, wall, max_gap=2.0):
        s = self.samples
        if not s or wall < s[0][0] - max_gap or wall > s[-1][0] + max_gap:
            return None
        import bisect
        i = bisect.bisect_left(s, (wall, -1e18))
        if i <= 0:
            (w0, s0), (w1, s1) = s[0], s[min(1, len(s) - 1)]
        elif i >= len(s):
            (w0, s0), (w1, s1) = s[max(len(s) - 2, 0)], s[-1]
        else:
            (w0, s0), (w1, s1) = s[i - 1], s[i]
        if w1 - w0 < 1e-9:
            return s0
        return s0 + (wall - w0) * (s1 - s0) / (w1 - w0)

    def span(self, a, b):
        sa, sb = self.at(a), self.at(b)
        return (sb - sa) if sa is not None and sb is not None else None


# --------------------------------------------------------------------------- measuring

def _window(seq, a, b, key=lambda x: x[0]):
    return [x for x in seq if a <= key(x) <= b]


def _ratio_limits(caps):
    lim = {}
    for it in caps["limits"]["joints"]["items"]:
        lim[it["name"]] = it
    return lim


def motion_segments(js):
    segs = []
    last = None
    for t, _, vel, _s in js:
        if vel is None:
            continue
        if any(abs(vel[j]) > MOVE_EPS[j] for j in UR):
            if last is None or t - last > BRIDGE_S:
                segs.append([t, t])
            segs[-1][1] = t
            last = t
    return segs


def rtf_min(clock, a=None, b=None, span=2.0, min_span=1.0):
    c = clock if a is None else _window(clock, a, b)
    vals, i = [], 0
    for k in range(len(c)):
        while c[k][0] - c[i][0] > span:
            i += 1
        dt = c[k][0] - c[i][0]
        if dt >= min_span:
            vals.append((c[k][1] - c[i][1]) / dt)
    return min(vals) if vals else None


def classify_rejection(window_requests, window_plans, rosout, segs, a, b, limits):
    """(rejection_reason, moveit_error_code, planning_time_s or None, (t_request, t_outcome))."""
    fails = [(t, PLAN_FAIL_RE.search(msg).group(1)) for t, _, _, msg in _window(rosout, a, b)
             if PLAN_FAIL_RE.search(msg)]
    req = window_requests[-1] if window_requests else None
    plan_after = [p for p in window_plans if req is None or p[0] >= req[0]]
    planning_time = None
    edges = (None, None)
    code = None
    if req is not None:
        if plan_after:
            planning_time = plan_after[0][0] - req[0]
            edges = (req[0], plan_after[0][0])
            code = ERROR_CODES["SUCCESS"]
        later_fails = [f for f in fails if f[0] >= req[0]]
        if later_fails:
            if planning_time is None:
                planning_time = later_fails[0][0] - req[0]
                edges = (req[0], later_fails[0][0])
            if not plan_after or later_fails[-1][0] > plan_after[-1][0]:
                code = ERROR_CODES.get(later_fails[-1][1], ERROR_CODES["FAILURE"])
    moved = bool(segs)
    if moved and (code is None or code == 1):
        return "not_rejected", code, planning_time, edges
    if req is None and not fails:
        return ("not_rejected" if moved else "unknown"), code, planning_time, edges
    # out-of-range target according to the contract
    if req is not None:
        for j, q in req[1].items():
            lim = limits.get(j)
            if lim and not (lim["position_min"] - 1e-6 <= q <= lim["position_max"] + 1e-6):
                return "joint_limit", code, planning_time, edges
    name = next((n for n, c in ERROR_CODES.items() if c == code), None)
    if name == "TIMED_OUT":
        return "planning_timeout", code, planning_time, edges
    if name in ("GOAL_IN_COLLISION",):
        return "goal_in_collision", code, planning_time, edges
    if name in ("START_STATE_IN_COLLISION", "START_STATE_INVALID"):
        return "start_in_collision", code, planning_time, edges
    if name and name.startswith("INVALID_"):
        return "invalid_request", code, planning_time, edges
    if name in ("PLANNING_FAILED", "FAILURE", "NO_IK_SOLUTION", "GOAL_STATE_INVALID"):
        return "planning_failed", code, planning_time, edges
    return ("not_rejected" if moved else "unknown"), code, planning_time, edges


def measure_window(ev, a, b, limits, clock=None):
    """[(metric, value or None, unit, source, note, clock)] for one test-case window."""
    out = []
    clock = clock or SimClock(ev)
    js = _window(ev.js, a, b)
    have_js = len(js) >= 2
    js_src = "/sim/joint_states (robot.mcap)"
    lim_src = "/sim/joint_states + robot_capabilities.json"

    def put(metric, value, unit, source, note=None, clk="sim"):
        out.append((metric, value, unit, source, note, clk))

    def sim_of(sample):
        """sim time of a joint state sample: its header stamp, else the wall -> sim map."""
        return sample[3] if sample[3] > 0 else clock.at(sample[0])

    # collisions (MoveIt monitor)
    checks = [c for c in ev.collisions if c.get("event") == "check" and c.get("ok")
              and a <= c.get("wall", 0) <= b]
    if checks:
        n, prev = 0, True
        for c in checks:
            if prev and not c["valid"]:
                n += 1
            prev = c["valid"]
        contacts = sorted({p for c in checks if not c["valid"] for p in c.get("contacts", [])})
        put("collision_count", n, "count", "/sim/check_state_validity (collisions.jsonl)",
            ("%d checks; contacts: %s" % (len(checks), ", ".join(contacts))) if contacts else "%d checks" % len(checks))
    else:
        put("collision_count", None, "count", "/sim/check_state_validity (collisions.jsonl)",
            "no answer from the service in this window")

    segs = motion_segments(js) if have_js else []
    if have_js:
        put("trajectory_duration_s", round(segs[-1][1] - segs[0][0], 3) if segs else 0.0, "s", js_src + " receive time",
            "%d motion segment(s)" % len(segs), clk="wall")
        if segs:
            by_t = {x[0]: x for x in js}
            s0, s1 = sim_of(by_t[segs[0][0]]), sim_of(by_t[segs[-1][1]])
            dur = round(s1 - s0, 3) if s0 is not None and s1 is not None else None
            put("trajectory_duration_s", dur, "s", js_src + " header stamps (sim)",
                "%d motion segment(s)" % len(segs) if dur is not None else "no sim time for the motion")
        else:
            put("trajectory_duration_s", 0.0, "s", js_src + " header stamps (sim)", "no motion")
        vel_ok = all(v is not None for _, _, v, _s in js)
        if vel_ok:
            vr = max(abs(v[j]) / limits[j]["max_velocity"] for _, _, v, _s in js for j in UR)
            put("max_velocity_ratio", round(vr, 4), "ratio", lim_src)
            ds = js[::4]
            ar = 0.0
            for (t1, _, v1, s1), (t2, _, v2, s2) in zip(ds, ds[1:]):
                dt = (s2 - s1) if s1 > 0 and s2 > 0 else (t2 - t1)
                if dt > 1e-3:
                    ar = max(ar, max(abs(v2[j] - v1[j]) / dt / limits[j]["max_acceleration"] for j in UR))
            put("max_acceleration_ratio", round(ar, 4), "ratio", lim_src, "velocity sampled at 50 Hz, sim time")
        else:
            put("max_velocity_ratio", None, "ratio", lim_src, "joint_states without velocity")
            put("max_acceleration_ratio", None, "ratio", lim_src, "joint_states without velocity")
        ds = js[::4]
        pl = sum(abs(q2[j] - q1[j]) for (_, q1, _, _), (_, q2, _, _) in zip(ds, ds[1:]) for j in REVOLUTE)
        rl = sum(abs(q2[RAIL] - q1[RAIL]) for (_, q1, _, _), (_, q2, _, _) in zip(ds, ds[1:]))
        put("path_length", round(pl, 4), "rad", js_src, "six revolute joints, 50 Hz")
        put("rail_path_length_m", round(rl, 4), "m", js_src)
        viol, inside = 0, True
        for _, q, _, _ in js:
            bad = any(not (limits[j]["position_min"] - 1e-3 <= q[j] <= limits[j]["position_max"] + 1e-3) for j in UR)
            if bad and inside:
                viol += 1
            inside = not bad
        put("position_limit_violation_count", viol, "count", lim_src)
    else:
        for mname, unit in (("trajectory_duration_s", "s"), ("max_velocity_ratio", "ratio"),
                            ("max_acceleration_ratio", "ratio"), ("path_length", "rad"),
                            ("rail_path_length_m", "m"), ("position_limit_violation_count", "count")):
            put(mname, None, unit, js_src, "no joint states in this window")
            if unit == "s":
                put(mname, None, unit, js_src, "no joint states in this window", clk="wall")

    reqs = _window(ev.requests, a, b)
    plans = _window(ev.plans, a, b)
    put("trajectory_planned_s", round(sum(p[1] for p in plans), 3) if plans else None, "s",
        "/sim/display_planned_path time_from_start (robot.mcap)",
        None if plans else "no planned trajectory in this window")

    target, tsrc = None, None
    if reqs and reqs[-1][1]:
        target, tsrc = reqs[-1][1], "/sim/motion_plan_request joint goal"
    elif plans:
        target, tsrc = plans[-1][2], "last point of /sim/display_planned_path"
    if target and have_js:
        q_end = js[-1][1]
        rev = [abs(q_end[j] - target[j]) for j in REVOLUTE if j in target]
        put("final_joint_error_rad", round(max(rev), 5) if rev else None, "rad",
            "/sim/joint_states vs " + tsrc, None if rev else "goal has no revolute joint")
        if RAIL in target:
            put("final_rail_error_m", round(abs(q_end[RAIL] - target[RAIL]), 5), "m", "/sim/joint_states vs " + tsrc)
        else:
            put("final_rail_error_m", None, "m", tsrc, "goal does not constrain the rail")
    else:
        put("final_joint_error_rad", None, "rad", "/sim/joint_states vs goal", "no goal in this window")
        put("final_rail_error_m", None, "m", "/sim/joint_states vs goal", "no goal in this window")

    ctrl = _window(ev.ctrl, a, b)
    put("tracking_error_rad", round(max(c[1] for c in ctrl), 5) if ctrl else None, "rad",
        "controller_state (robot.mcap)", None if ctrl else "no controller state in this window")

    reason, code, ptime, (pa, pb) = classify_rejection(reqs, plans, ev.rosout, segs, a, b, limits)
    src = "/sim/motion_plan_request + /sim/display_planned_path + /rosout + /sim/joint_states"
    put("planning_time_s", round(ptime, 3) if ptime is not None else None, "s", src + " receive time",
        None if ptime is not None else "no plan request in this window", clk="wall")
    ps = clock.span(pa, pb) if pa is not None else None
    put("planning_time_s", round(ps, 3) if ps is not None else None, "s", src + " (sim via %s)" % clock.source,
        None if ps is not None else ("no plan request in this window" if pa is None else "no sim time"))
    put("moveit_error_code", code, "code", src, None if code is not None else "no planning outcome in this window")
    put("rejection_reason", reason, "enum", src)
    return out


# --------------------------------------------------------------------------- run

def final_state_valid(ev, a, b):
    """Last MoveIt validity answer inside the window: True / False / None (no answer)."""
    checks = [c for c in ev.collisions if c.get("event") == "check" and c.get("ok") and a <= c.get("wall", 0) <= b]
    return checks[-1]["valid"] if checks else None


def build(run_id, test_case_id, window, ev, limits, reset_status, reset_tiers, env_fingerprint, run_window):
    """metrics.json of one run (= one test case).

    window     : (start, end) wall clock of the test case from timing.json, or None
    run_window : (start, end) wall clock of the pytest session (RTF), or None
    A legacy run (test_case_id None) is measured over the whole session.
    """
    meas = []
    clock = SimClock(ev)

    def add(metric, value, unit, source, note=None, clk="sim"):
        d = {"metric": metric, "value": value, "unit": unit, "source": source, "test_case_id": test_case_id,
             "clock": clk, "run_id": run_id, "status": "measured" if value is not None else "unavailable"}
        if note:
            d["note"] = note
        meas.append(d)

    # RTF over the session
    def _rtf(series):
        return rtf_min(series, *run_window) if run_window else rtf_min(series)
    r, src, note = _rtf(ev.gz_stats), "Gazebo /world/ifarlab/stats sim time vs wall clock (gz_stats.jsonl)", None
    if r is None:
        r, src = _rtf(ev.clock), "ROS /clock vs wall clock (robot.mcap)"
        note = "no Gazebo statistics; fell back to /clock" if r is not None else \
            "neither Gazebo statistics nor /clock samples in the test session"
    add("rtf_min", round(r, 4) if r is not None else None, "ratio", src, note=note)
    add("reset_status", reset_status, "enum", "[harness] reset: line (harness.log)",
        note=None if reset_status else "no reset line")
    add("reset_ok", (reset_status in ("already_home", "homed")) if reset_status else None, "bool",
        "[harness] reset: line (harness.log)")
    add("env_fingerprint", env_fingerprint, "sha256", "env.json")

    w = window if (window and window[0] is not None and window[1] is not None) else None
    if w is None and test_case_id is None and run_window:
        w = run_window
    if w is None:
        add("tc_start_s", None, "s", "timing.json", "no test window")
        add("tc_end_s", None, "s", "timing.json", "no test window")
        add("scene_clean", None, "bool", "reset tiers + /sim/check_state_validity", "no test window")
        for mname, unit in sorted(_TC_METRICS.items()):
            add(mname, None, unit, "timing.json", "no test window")
            if unit == "s":
                add(mname, None, unit, "timing.json", "no test window", clk="wall")
        return _doc(run_id, test_case_id, meas, clock)
    a, b = w
    ta, tb = clock.at(a), clock.at(b)
    add("tc_start_s", round(ta, 3) if ta is not None else None, "s", "harness timing marks via %s" % clock.source,
        None if ta is not None else "no sim time at the window start")
    add("tc_end_s", round(tb, 3) if tb is not None else None, "s", "harness timing marks via %s" % clock.source,
        None if tb is not None else "no sim time at the window end")
    add("test_duration_s", round(b - a, 3), "s", "pytest timing plugin (timing.json)", clk="wall")
    add("test_duration_s", round(tb - ta, 3) if ta is not None and tb is not None else None, "s",
        "pytest timing plugin (timing.json) via %s" % clock.source, None if ta is not None and tb is not None else "no sim time")
    # scene check (EXE-02): objects the test left (reset tiers) and the robot's state at the end
    tiers_clean = scene_clean_from_tiers(reset_status, reset_tiers)
    end_valid = final_state_valid(ev, a, b)
    if tiers_clean is False or end_valid is False:
        sc = False
    elif tiers_clean is None and end_valid is None:
        sc = None
    else:
        sc = True if (tiers_clean is not False and end_valid is not False) else False
    add("scene_clean", sc, "bool", "reset tiers (objects the test left) + last /sim/check_state_validity in the window",
        "tiers=%s, end state %s" % (reset_tiers, {True: "valid", False: "in collision", None: "unknown"}[end_valid]))
    for (mname, value, unit, source, note, clk) in measure_window(ev, a, b, limits, clock):
        add(mname, value, unit, source, note, clk)
    return _doc(run_id, test_case_id, meas, clock)


def _doc(run_id, test_case_id, meas, clock):
    return {"schema_version": "1.0", "run_id": run_id, "test_case_id": test_case_id,
            "extractor_version": EXTRACTOR_VERSION, "sim_clock_source": clock.source, "measurements": meas}


_TC_METRICS = {
    "test_duration_s": "s", "collision_count": "count", "trajectory_duration_s": "s",
    "trajectory_planned_s": "s", "max_velocity_ratio": "ratio",
    "max_acceleration_ratio": "ratio", "path_length": "rad", "rail_path_length_m": "m",
    "position_limit_violation_count": "count", "final_joint_error_rad": "rad",
    "final_rail_error_m": "m", "tracking_error_rad": "rad", "planning_time_s": "s",
    "moveit_error_code": "code", "rejection_reason": "enum",
}


def contract_limits(contract_path):
    with open(contract_path) as f:
        return _ratio_limits(json.load(f))
