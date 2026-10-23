#!/bin/sh
# Wait (polling /proc/meminfo, max 3 h) for >= 10 GiB + ~2 GiB job RAM and >= 10 GiB disk, then run
# one Blender job under prlimit 8 GiB. The script itself acquires the shared FIFO render slot and
# re-checks the reserves after acquiring.  Usage: run_blender.sh script.py [args...]
script=$1; shift
WT=$(cd "$(dirname "$0")/../../../.." && pwd)
for i in $(seq 1 1080); do
  avail=$(awk '/MemAvailable/ {print $2}' /proc/meminfo)
  disk=$(df -k --output=avail "$WT" | tail -1)
  if [ "$avail" -ge 12582912 ] && [ "$disk" -ge 10485760 ]; then
    exec prlimit --as=8589934592 blender --background --factory-startup --python "$script" -- "$@"
  fi
  [ $((i % 30)) -eq 1 ] && echo "waiting for RAM/disk reserve: avail=${avail}kB disk=${disk}kB"
  sleep 10
done
echo "reserve never available" >&2; exit 3
