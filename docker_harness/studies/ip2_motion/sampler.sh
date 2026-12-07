#!/bin/bash
# 1 Hz: unix time, sectors written on the stlc_runs partition, load1, MemAvailable kB, running stlc containers
dev=$(basename $(df --output=source ~/stlc_runs | tail -1))
while :; do
  sec=$(awk -v d="$dev" '$3==d {print $10}' /proc/diskstats)
  echo "$(date +%s.%N) $sec $(cut -d' ' -f1 /proc/loadavg) $(awk '/MemAvailable/{print $2}' /proc/meminfo) $(docker ps -q --filter name=stlc-twin | wc -l)"
  sleep 1
done
