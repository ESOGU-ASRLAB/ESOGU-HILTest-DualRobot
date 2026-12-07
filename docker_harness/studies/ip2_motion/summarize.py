import collections, glob, json, os, statistics, sys
root = os.path.expanduser("~/stlc_runs/ip1_acceptance/runs")
rows = []
for d in sorted(glob.glob(os.path.join(root, "R-*"))):
    p = os.path.join(d, "harness.log")
    if not os.path.exists(p):
        continue
    for line in open(p, errors="replace"):
        if line.startswith("STUDY "):
            rows.append(json.loads(line[6:]))
by = collections.defaultdict(list)
for r in rows:
    by[(r["target"], r["plan_time"], r["attempts"], r["scaling"])].append(r)
targets = sorted({k[0] for k in by})
print("%-26s %-10s %-9s %-7s %-10s %-22s %s" % ("target", "plan_time", "attempts", "scale", "valid", "planned_s (median, range)", "plan wall s (median)"))
for t in targets:
    for k in sorted(k for k in by if k[0] == t):
        rs = by[k]
        ok = [r for r in rs if r["ok"]]
        ds = [r["planned_s"] for r in ok if r["planned_s"] is not None]
        print("%-26s %-10s %-9s %-7s %-10s %-22s %s" % (t, k[1], k[2], k[3], "%d/%d" % (len(ok), len(rs)),
              ("%.1f (%.1f-%.1f)" % (statistics.median(ds), min(ds), max(ds))) if ds else "-",
              "%.2f" % statistics.median(r["wall_plan_s"] for r in rs)))
