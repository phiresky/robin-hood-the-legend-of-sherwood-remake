#!/bin/bash
# Waits for the bake batch, then restore -> filled first-hit guard -> card renders per tree (one slot each, prlimit 8 GiB).
cd "$(dirname "$0")/.."
R2=/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/restart2
declare -A A=([2]=tree02-isolated-prototype-v7 [3]=tree03-ridge-leaf-derivative-v2 [4]=tree04-crown-prototype-v1 [5]=tree05-crown-prototype-v5 [6]=tree06-crown-prototype-v4 [7]=tree07-crown-prototype-v3 [8]=tree08-crown-prototype-v1 [9]=tree09-crown-prototype-v2)
until grep -q BAKE_DONE logs/bake-batch.txt 2>/dev/null; do sleep 20; done
for t in 2 3 4 5 6 7 8 9; do
  tt=$(printf %02d $t); W=trees/tree$tt/wood-input
  [ -d $W/packet/experiment/baked-projection-v1 ] || { echo "tree$tt no bake" >> logs/post-batch.txt; continue; }
  [ -d $W/source-restored-fill-v1 ] || timeout 3600 prlimit --as=8589934592 blender --background --factory-startup --python-exit-code 1 --python tools/restore_fill.py -- $t > logs/restore-$tt.log 2>&1 || { echo "tree$tt restore FAIL" >> logs/post-batch.txt; continue; }
  [ -d trees/tree$tt/firsthit-filled ] || timeout 5400 prlimit --as=8589934592 blender --background --factory-startup --python-exit-code 1 --python tools/firsthit.py -- $R2/${A[$t]}/worker.blend $W/source-restored-fill-v1/worker.blend trees/tree$tt/firsthit-filled > logs/firsthit-filled-$tt.log 2>&1 || { echo "tree$tt firsthit-filled FAIL" >> logs/post-batch.txt; continue; }
  [ -d renders/tree$tt ] || timeout 3600 prlimit --as=8589934592 blender --background --factory-startup --python-exit-code 1 --python tools/render_card.py -- $t > logs/card-$tt.log 2>&1 || { echo "tree$tt card FAIL" >> logs/post-batch.txt; continue; }
  echo "tree$tt OK $(grep -o 'FIRSTHIT.*' logs/firsthit-filled-$tt.log)" >> logs/post-batch.txt
done
echo POST_DONE >> logs/post-batch.txt
