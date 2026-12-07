#!/usr/bin/env python3
"""Records Gazebo's own world statistics of one twin during a run, outside the
test container: /world/ifarlab/stats in partition $GZ_PARTITION (gz-transport,
independent of the ROS bridge). One JSON line per message: wall time, sim time,
Gazebo's real_time_factor, paused. rtf_min is measured from these (design doc 4:
"Gazebo istatistikleri"); the recorded ROS /clock is only a fallback.

Measured 2026-11-19 with 16 twins: on 4 twins the ROS bridge delivered no /clock
to new subscribers while Gazebo itself ran normally -- that is why the RTF source
is Gazebo and not /clock.

    GZ_PARTITION=twinN gz_stats_recorder.py --out gz_stats.jsonl    (stop with SIGINT/SIGTERM)
"""
import argparse
import json
import signal
import sys
import threading
import time

TOPIC = "/world/ifarlab/stats"
RESUBSCRIBE_S = 8


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--rate", type=int, default=10, help="max messages per second kept")
    a = ap.parse_args()
    from gz.transport13 import Node, SubscribeOptions
    from gz.msgs10.world_stats_pb2 import WorldStatistics

    out = open(a.out, "a", buffering=1)
    lock = threading.Lock()

    def on_stats(msg):
        rec = {"wall": time.time(), "sim": msg.sim_time.sec + msg.sim_time.nsec * 1e-9,
               "rtf": msg.real_time_factor, "paused": bool(msg.paused)}
        with lock:
            out.write(json.dumps(rec) + "\n")

    # gz-transport discovery is multicast: with 16 twins starting runs together a new
    # subscriber sometimes never discovers the publisher (23 Nov: 1 of 16, also with a 30 s
    # wait). Until the first message arrives, re-create the node and subscribe again every
    # RESUBSCRIBE_S seconds; once data flows, keep that subscription.
    got = threading.Event()

    def cb(msg):
        got.set()
        on_stats(msg)

    stop = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: stop.set())
    tries = 0
    while not stop.is_set():
        node = Node()
        opts = SubscribeOptions()
        opts.msgs_per_sec = max(1, a.rate)
        tries += 1
        if not node.subscribe(WorldStatistics, TOPIC, cb, opts):
            print("cannot subscribe to %s" % TOPIC, file=sys.stderr)
            return 1
        if got.wait(RESUBSCRIBE_S) or stop.is_set():
            break
        print("no %s after %d s (try %d); subscribing again" % (TOPIC, RESUBSCRIBE_S, tries), file=sys.stderr, flush=True)
        node.unsubscribe(TOPIC)
        del node
    stop.wait()
    node.unsubscribe(TOPIC)
    with lock:
        out.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
