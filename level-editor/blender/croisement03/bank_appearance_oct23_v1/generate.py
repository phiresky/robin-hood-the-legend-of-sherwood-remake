"""Run ONE user-approved OpenRouter stone-fill generation for the whole bank 052+053+054.

python3 -I generate.py
Approved card: croisement03-bank-052-054-fill-input (gallery-v3/user-approval-oct23-v1.json).
The approved packet fill-input-bank-v3 is copied byte-exact (every file verified against
assembly-v3.json targets.bank.packet_files) into <work>/experiment, and approval.json binding the
receipt is written there (the packet itself was written driver-compatible WITHOUT approval.json and
is never modified). Command = the tree-wood precedent (generate-textures.ts --provider openrouter
--prompt-variant short --no-mask --lighting-reference solid.png), no auxiliary references.
NODE_USE_ENV_PROXY=1. The key is read by the pipeline from level-editor/.env and never printed or
recorded. Refuses to run twice.
"""
import sys, json, hashlib, os, shutil, subprocess, time
from pathlib import Path

WT = Path(__file__).resolve().parents[4]
L = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
FI = L / 'bank-appearance-fill-input-oct23-v1'
PACKET = FI / 'fill-input-bank-v3'
RECEIPT = FI / 'gallery-v3/user-approval-oct23-v1.json'
RECEIPT_SHA = '43421852fa6321ae54b654cde949ef26ab341872141db87b545c919beae9050c'
GALLERY_SHA = '8feae235e3f22cf22b76db78bd32895ae4095eddb2dd5a303201b63d9c22aa59'
CARD = 'croisement03-bank-052-054-fill-input'
WORK = L / 'bank-appearance-oct23-v1'
E = WORK / 'experiment'
SUFFIX = ('Complete only the unknown bank surfaces with weathered tan and grey stone with moss that continues the visible exact-source '
          'stone of this same bank (its colour, value, grain and scale). Preserve every silhouette, position and all eight views exactly. '
          'Do not add new objects, vegetation, plants, sky or background details. Avoid broad painted stripes, gray blank patches and '
          'high-contrast white highlights. Keep the lighting from the aligned solid reference.')


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def prepare():
    assert sha(RECEIPT) == RECEIPT_SHA and sha(FI / 'gallery-v3/manifest.json') == GALLERY_SHA
    receipt = json.loads(RECEIPT.read_text())
    assert receipt['gallery_manifest_sha256'] == GALLERY_SHA
    assert next(c for c in receipt['cards'] if c['id'] == CARD)['decision'] == 'APPROVED'
    files = json.loads((FI / 'assembly-v3.json').read_text())['targets']['bank']['packet_files']
    actual = sorted(str(p.relative_to(PACKET)) for p in PACKET.rglob('*') if p.is_file())
    assert actual == sorted(files), 'packet file set differs from assembly-v3'
    for rel, h in files.items():
        assert sha(PACKET / rel) == h, rel
    gallery = json.loads((FI / 'gallery-v3/manifest.json').read_text())
    card = next(c for c in gallery['cards'] if c['id'] == CARD)
    assert card['views_json_sha256'] == files['views.json']
    E.mkdir(parents=True, exist_ok=False)
    for rel in files:
        (E / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PACKET / rel, E / rel)
        assert sha(E / rel) == files[rel]
    views = json.loads((E / 'views.json').read_text())
    revision = hashlib.sha256(json.dumps({g: m['editable_master_sha256'] + m['approved_glb_sha256'] for g, m in sorted(views['models'].items())},
                                         sort_keys=True).encode()).hexdigest()
    approval = dict(status='approved', approved_by='user', asset_id='croisement03-bank-052-054', asset_ids=views['asset_ids'],
                    scope='fill input for ONE texture generation; appearance not approved', exact_user_text=receipt['user_statement'],
                    geometry_revision=revision, geometry_approval=views['geometry_approval'], models=views['models'],
                    input_sha256=sha(E / 'input.png'), mask_sha256=sha(E / 'mask.png'), solid_sha256=sha(E / 'solid.png'),
                    lighting_sha256=sha(E / 'solid.png'), views_json_sha256=sha(E / 'views.json'),
                    source_decision=dict(fill_input_card=CARD, fill_input_receipt=str(RECEIPT), fill_input_receipt_sha256=RECEIPT_SHA,
                                         gallery_manifest_sha256=GALLERY_SHA, packet=str(PACKET), packet_files=files,
                                         not_chosen=[c['id'] for c in receipt['cards'] if c['decision'] == 'NOT_CHOSEN']),
                    texture_approval='pending')
    (E / 'approval.json').write_text(json.dumps(approval, indent=2) + '\n')
    return files


def main():
    run = WORK / 'generation-run.json'
    g = E / 'generation-short-no-mask-with-lighting-openrouter'
    assert not run.exists() and not E.exists(), 'Already prepared/generated; one generation per approved input'
    files = prepare()
    assert shutil.disk_usage(WT).free >= 10 * 1024 ** 3
    argv = ['node', 'level-editor/pipeline/src/refinement/generate-textures.ts', str(E), '--generate', '--provider', 'openrouter',
            '--prompt-variant', 'short', '--no-mask', '--lighting-reference', str(E / 'solid.png'), '--prompt-suffix', SUFFIX]
    env = dict(os.environ, NODE_USE_ENV_PROXY='1')
    started = time.time()
    p = subprocess.run(['prlimit', '--as=8589934592'] + argv, cwd=WT, env=env, capture_output=True, text=True, timeout=1800)
    (WORK / 'generation-stdout.log').write_text(p.stdout[-20000:]); (WORK / 'generation-stderr.log').write_text(p.stderr[-20000:])
    record = dict(card=CARD, returncode=p.returncode, started=started, seconds=round(time.time() - started, 1), cwd=str(WT),
                  argv=argv, env_added={'NODE_USE_ENV_PROXY': '1'}, key='read by pipeline from level-editor/.env; not recorded',
                  approval_json_sha256=sha(E / 'approval.json'), input_sha256=sha(E / 'input.png'), mask_sha256=sha(E / 'mask.png'),
                  lighting_sha256=sha(E / 'solid.png'), fill_input_receipt=str(RECEIPT), fill_input_receipt_sha256=RECEIPT_SHA,
                  packet=str(PACKET), packet_files_verified=len(files))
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
    print(json.dumps({k: record.get(k) for k in ('returncode', 'seconds', 'model', 'maskSent', 'raw_sha256', 'usage')}))
    return p.returncode


if __name__ == '__main__':
    sys.exit(main())
