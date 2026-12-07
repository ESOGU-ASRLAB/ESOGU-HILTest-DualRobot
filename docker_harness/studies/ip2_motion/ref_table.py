import collections, json, os, statistics, sys
sys.path.insert(0, os.path.expanduser("~/colcon_ws/src/docker_harness"))
from stlc_trace import config, archive
cfg = config.load()
rows = collections.defaultdict(list)
for rf in archive.iter_runs(cfg["runs_root"]):
    if not rf.exists("verdict.json"):
        continue
    v = rf.read_json("verdict.json")
    if not (v.get("submission_id") or "").startswith("S-2026-11-23-001"):
        continue
    m = {(x["metric"], x["clock"]): x["value"] for x in rf.read_json("metrics.json")["measurements"]}
    rows[v["test_case_id"]].append((rf.run_id, v["verdict"], m))
keys = [("trajectory_duration_s", "sim"), ("trajectory_duration_s", "wall"), ("trajectory_planned_s", "sim"),
        ("final_joint_error_rad", "sim"), ("path_length", "sim"), ("max_velocity_ratio", "sim"),
        ("max_acceleration_ratio", "sim"), ("tracking_error_rad", "sim"), ("planning_time_s", "sim"),
        ("test_duration_s", "sim"), ("rtf_min", "sim"), ("collision_count", "sim")]
for tc in sorted(rows):
    print("==", tc)
    for rid, ver, m in rows[tc]:
        print("  %s %-12s %s" % (rid, ver, "  ".join("%s=%s" % (k[0][:14] + ("/w" if k[1] == "wall" else ""), m.get(k)) for k in keys[:5] + keys[9:11])))
    ok = [m for _r, ver, m in rows[tc]]
    for k in keys:
        vals = [m.get(k) for m in ok if isinstance(m.get(k), (int, float))]
        if len(vals) >= 2:
            mean = statistics.mean(vals)
            print("    %-34s mean %.4f  sd %.4f  range %.4f  cv %s" % ("%s(%s)" % k, mean, statistics.stdev(vals), max(vals) - min(vals),
                  ("%.1f%%" % (100 * statistics.stdev(vals) / mean)) if mean else "-"))
