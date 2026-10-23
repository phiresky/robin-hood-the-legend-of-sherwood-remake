#!/usr/bin/env python3
"""Extract patch triggers for the 14 C3 families from freshly decompiled scripts (scripts-decompiled/*.ts).
For every ApplyPatch / SetPatchAnimationActive / AddRepulsiveZoneForHole on a family patch: class, method and the
innermost enclosing if-conditions (indentation stack)."""
import json, re, collections
from pathlib import Path
W = Path(__file__).resolve().parents[1]
scope = json.load(open('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/state-scope.json'))
byrt = {(x['mission'], x['runtime_patch_index']): (fam, x['id']) for fam, l in scope['profile_families'].items() for x in l}
rows = []
for f in sorted((W / 'scripts-decompiled').glob('*.ts')):
    mission = f.stem; lines = f.read_text().splitlines()
    names = {m.group(1): int(m.group(2)) for m in (re.match(r'\s+(\w+): GetPatchScript\((\d+)\)', l) for l in lines) if m}
    cls = meth = None; stack = []
    for i, l in enumerate(lines):
        ind = len(l) - len(l.lstrip())
        if m := re.match(r'class (\w+)', l): cls = m.group(1); stack = []
        if m := re.match(r'    (\w+)\(.*\)(: \w+)? \{', l): meth = m.group(1); stack = []
        while stack and stack[-1][0] >= ind: stack.pop()
        if m := re.match(r'\s*(?:\} else )?if \((.*)\) \{', l.strip() and l): stack.append((ind, m.group(1)))
        elif l.strip().startswith('} else {') and stack: stack[-1] = (stack[-1][0], 'NOT(' + stack[-1][1] + ')')
        for call in ('ApplyPatch', 'SetPatchAnimationActive', 'AddRepulsiveZoneForHole'):
            for m in re.finditer(call + r'\((?:/\*patch\*/ )?Patches\.(\w+)', l):
                rt = names.get(m.group(1))
                if (mission, rt) in byrt:
                    fam, pid = byrt[(mission, rt)]
                    rows.append(dict(family=fam, patch=pid, mission=mission, call=call, script_class=cls, method=meth, conditions=[c for _, c in stack], line=i + 1, text=l.strip()))
(W / 'analysis/triggers.json').write_text(json.dumps(dict(status='READ_ONLY_TRIGGER_EXTRACTION', method=__doc__, rows=rows), indent=1) + '\n')
by = collections.defaultdict(collections.Counter)
for r in rows: by[r['family']][(r['call'], r['script_class'].rsplit('_', 1)[0] if r['script_class'] else None, r['method'], ' & '.join(r['conditions'])[:90])] += 1
for fam, c in by.items():
    print('##', fam)
    for k, v in c.most_common(): print('  ', v, k)
missing = [x['id'] for l in scope['profile_families'].values() for x in l if not any(r['patch'] == x['id'] and r['call'] == 'ApplyPatch' for r in rows)]
print('instances with no ApplyPatch call found:', missing)
