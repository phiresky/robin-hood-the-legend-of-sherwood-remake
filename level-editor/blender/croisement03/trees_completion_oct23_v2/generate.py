"""Run ONE approved OpenRouter bark-fill generation for a Tree02-09 packet and record provenance.

python3 -I generate.py <tree 2..9>
Command = the tree10/11 precedent (generate-textures.ts --provider openrouter --prompt-variant short
--no-mask --lighting-reference solid.png) WITHOUT auxiliary references (not in the approved card).
Model openai/gpt-image-2.5-sunburst. NODE_USE_ENV_PROXY=1 (srt proxy). The key is read by the
pipeline from level-editor/.env and never printed or recorded. Refuses to run twice.
"""
import sys, json, hashlib, os, subprocess, time
from pathlib import Path
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
V2 = Path(__file__).resolve().parents[1]
SUFFIX = ('Complete only the existing woody trunk and branches with bark that continues the visible native bark fragments of this same tree '
          '(their colour, value and fine grain). Preserve every trunk and branch silhouette, thickness, position and all eight views exactly. '
          'Do not add leaves, twigs, roots, bulges, geometry, moss clumps, ivy or background details. Avoid broad painted stripes, gray blank '
          'patches and high-contrast white highlights. Keep the calibrated lighting from the aligned solid reference.')


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main(t):
    e = V2 / 'trees' / f'tree{t:02}' / 'wood-input/packet/experiment'
    g = e / 'generation-short-no-mask-with-lighting-openrouter'
    run = e.parent / 'generation-run.json'
    assert not run.exists() and not (g / 'generated-raw.png').exists(), 'Already generated; one generation per approved input'
    ap = json.loads((e / 'approval.json').read_text())
    src = ap['source_decision']
    assert src['fill_input_card'] == f'croisement03-tree{t:02}-wood-fill-input' and sha(src['fill_input_receipt']) == src['fill_input_receipt_sha256']
    receipt = json.loads(Path(src['fill_input_receipt']).read_text())
    assert next(c for c in receipt['cards'] if c['id'] == src['fill_input_card'])['decision'] == 'APPROVED'
    assert ap['input_sha256'] == sha(e / 'input.png')
    argv = ['node', 'level-editor/pipeline/src/refinement/generate-textures.ts', str(e), '--generate', '--provider', 'openrouter',
            '--prompt-variant', 'short', '--no-mask', '--lighting-reference', str(e / 'solid.png'), '--prompt-suffix', SUFFIX]
    env = dict(os.environ, NODE_USE_ENV_PROXY='1')
    started = time.time()
    p = subprocess.run(['prlimit', '--as=8589934592'] + argv, cwd=ROOT, env=env, capture_output=True, text=True, timeout=1800)
    (e.parent / 'generation-stdout.log').write_text(p.stdout[-20000:]); (e.parent / 'generation-stderr.log').write_text(p.stderr[-20000:])
    record = dict(tree=t, returncode=p.returncode, started=started, seconds=round(time.time() - started, 1), cwd=str(ROOT),
                  argv=argv, env_added={'NODE_USE_ENV_PROXY': '1'}, key='read by pipeline from level-editor/.env; not recorded',
                  approval_json_sha256=sha(e / 'approval.json'), input_sha256=sha(e / 'input.png'), mask_sha256=sha(e / 'mask.png'),
                  lighting_sha256=sha(e / 'solid.png'), fill_input_receipt=src['fill_input_receipt'], fill_input_receipt_sha256=src['fill_input_receipt_sha256'])
    if (g / 'generation.json').exists():
        gen = json.loads((g / 'generation.json').read_text())
        record.update(generation_json=str(g / 'generation.json'), generation_json_sha256=sha(g / 'generation.json'),
                      model=gen.get('model'), provider=gen.get('provider'), maskSent=gen.get('maskSent'), cache=gen.get('cache'),
                      raw_sha256=sha(g / 'generated-raw.png') if (g / 'generated-raw.png').exists() else None,
                      preserved_sha256=sha(g / 'generated-preserved.png') if (g / 'generated-preserved.png').exists() else None)
        cache = Path(gen['cache']) if gen.get('cache') else None
        if cache and (cache / 'response.json').exists():
            resp = json.loads((cache / 'response.json').read_text())
            body = resp.get('body', {}) if isinstance(resp, dict) else {}
            record['usage'] = body.get('usage'); record['response_status'] = resp.get('status')
            record['response_sha256'] = sha(cache / 'response.json'); record['request_sha256'] = sha(cache / 'request.json')
    run.write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps({k: record.get(k) for k in ('tree', 'returncode', 'seconds', 'model', 'maskSent', 'raw_sha256', 'usage')}))
    return p.returncode


if __name__ == '__main__':
    sys.exit(main(int(sys.argv[1])))
