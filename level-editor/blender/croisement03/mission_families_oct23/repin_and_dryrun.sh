#!/bin/sh
# Re-prepare a publication against the LIVE shared index/retention, re-pin its executor, dry run, simulated-install validate,
# and rebuild its frozen packet. Usage (from the publication dir): sh ../tools/repin_and_dryrun.sh <stage-family-subdir>
set -e
python3 prepare_plan.py
python3 - <<'PY'
import json,hashlib
from pathlib import Path
P=Path('.').resolve(); sha=lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
Path('root-transaction/executor-pins.json').write_text(json.dumps({str(P/f):sha(P/f) for f in ['execute_transaction.py','core/transaction.py','core/restart44_static_transaction.py','validate_installed.mjs','prepare_plan.py','plan.json']},indent=1)+'\n')
PY
prlimit --as=8589934592 python3 execute_transaction.py > root-transaction/dry-run-stdout.json
python3 -c "import json; d=json.load(open('root-transaction/dry-run-stdout.json')); print(d['status'], d['records'], d['plan_sha256'], d['live_index_sha256'])"
LIB=/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/library; SIM=$PWD/.simlib; rm -rf $SIM; mkdir -p $SIM/mission-states/croisement03 $SIM/scenes
cp stage/index.json $SIM/mission-states/index.json; ln -s $LIB/scenes/croisement03.rhlos-map.json $SIM/scenes/; ln -s $LIB/c3-native-private $SIM/
for d in $LIB/mission-states/croisement03/*; do ln -s $d $SIM/mission-states/croisement03/; done
ln -sfn $PWD/stage/library/mission-states/croisement03/$1 $SIM/mission-states/croisement03/$1
prlimit --as=8589934592 node validate_installed.mjs $SIM plan.json root-transaction/simulated-installed-validation.json 2>&1 | tail -1
rm -rf $SIM
cd browser-packet-v1 && python3 build_packet.py | cut -c1-200 && python3 admit.py --verify-only 2>&1 | tail -1
