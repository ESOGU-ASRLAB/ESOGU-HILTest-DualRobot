#!/usr/bin/env python3
"""AT-02 injected fault (a motion parameter): copy the SUT packages of the workspace into DST
with hard links and give the six UR joints half of their URDF velocity limit in
sim_ifarlab_moveit_config/config/joint_limits.yaml. The changed file is written as a NEW
file (os.replace), so the workspace file is never touched. Prints DST.

    inject_fault.py DST
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from stlc_trace import config  # noqa: E402


def main(dst):
    cfg = config.load()
    src = cfg["src_root"]
    if os.path.isdir(dst):
        print(dst)
        return 0
    for _pkg, rel in cfg["sut"]["packages"].items():
        os.makedirs(os.path.dirname(os.path.join(dst, rel)), exist_ok=True)
        subprocess.run(["cp", "-al", os.path.join(src, rel), os.path.join(dst, rel)], check=True)
    p = os.path.join(dst, "sim_ifarlab_moveit_config", "config", "joint_limits.yaml")
    with open(os.path.join(os.path.dirname(HERE), "robot_capabilities.json")) as f:
        lim = {it["name"]: it for it in json.load(f)["limits"]["joints"]["items"]}
    text = open(p).read()
    for j in ("shoulder_pan", "shoulder_lift", "elbow", "wrist_1", "wrist_2", "wrist_3"):
        name = "sim_ur10e_%s_joint" % j
        head = "  %s:\n" % name
        assert text.count(head) == 1, name
        v = lim[name]["max_velocity"]
        text = text.replace(head, head + "    has_velocity_limits: true\n"
                            "    max_velocity: %.6f   # AT-02 INJECTED FAULT: half of %.6f\n" % (v / 2, v))
    with open(p + ".new", "w") as f:
        f.write(text)
    os.replace(p + ".new", p)
    print(dst)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
