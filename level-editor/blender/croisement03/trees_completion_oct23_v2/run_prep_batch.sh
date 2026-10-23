#!/bin/bash
# Sequential round-2 preparation; every Blender process holds one shared slot and runs under prlimit 8 GiB.
cd "$(dirname "$0")/.."
R2=/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/restart2
declare -A A=([2]=tree02-isolated-prototype-v7 [3]=tree03-ridge-leaf-derivative-v2 [4]=tree04-crown-prototype-v1 [5]=tree05-crown-prototype-v5 [6]=tree06-crown-prototype-v4 [7]=tree07-crown-prototype-v3 [8]=tree08-crown-prototype-v1 [9]=tree09-crown-prototype-v2)
for t in "$@"; do
  tt=$(printf %02d $t)
  [ -d trees/tree$tt/wood-input ] || timeout 2400 prlimit --as=8589934592 blender --background --factory-startup --python-exit-code 1 --python tools/prepare_wood.py -- $t > logs/prepare-$tt.log 2>&1 || { echo "tree$tt prepare FAIL" >> logs/prep-batch.txt; continue; }
  [ -d trees/tree$tt/firsthit-normalized ] || timeout 5400 prlimit --as=8589934592 blender --background --factory-startup --python-exit-code 1 --python tools/firsthit.py -- $R2/${A[$t]}/worker.blend trees/tree$tt/wood-input/normalized.blend trees/tree$tt/firsthit-normalized > logs/firsthit-normalized-$tt.log 2>&1 || { echo "tree$tt firsthit FAIL" >> logs/prep-batch.txt; continue; }
  [ -d trees/tree$tt/wood-input/packet ] || timeout 900 prlimit --as=8589934592 python3 -I tools/prepare_packet.py $t > logs/packet-$tt.log 2>&1 || { echo "tree$tt packet FAIL" >> logs/prep-batch.txt; continue; }
  echo "tree$tt OK $(grep -o 'FIRSTHIT.*' logs/firsthit-normalized-$tt.log)" >> logs/prep-batch.txt
done
echo PREP_DONE >> logs/prep-batch.txt
