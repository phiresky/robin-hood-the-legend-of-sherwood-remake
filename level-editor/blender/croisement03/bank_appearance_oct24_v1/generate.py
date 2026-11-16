"""Run ONE root-approved OpenRouter fill generation for one card of bank-appearance-fill-input-oct24-v1/gallery-v1.

python3 -I generate.py <card key: 053-054-closure | group-094 | group-095 | group-096 | group-097>
Receipt: gallery-v1/root-decision-oct24-v1.json (root, under the user's delegation of 2026-10-24), bound to the
gallery manifest; approves each fill input and ONE paid generation per card. The approved packet is copied
byte-exact (verified against assembly-v1.json packet_files and the card's views_json_sha256) into
<work>/<card>/experiment with approval.json binding the receipt (the pipeline requires approved_by "user"; the
record names root as the decider acting on the user's delegation). Command = the oct23 bank precedent
(generate-textures.ts --provider openrouter --prompt-variant short --no-mask --lighting-reference solid.png).
node runs WITHOUT an address-space cap (it reserves virtual memory) under an RSS watchdog (kill above 4 GiB).
The key is read by the pipeline from level-editor/.env and never printed or recorded. Refuses to run twice.
"""
import sys, json, hashlib, os, shutil, subprocess, time
from pathlib import Path

WT = Path(__file__).resolve().parents[4]
L = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
FI = L / 'bank-appearance-fill-input-oct24-v1'
RECEIPT = FI / 'gallery-v1/root-decision-oct24-v1.json'
GALLERY_SHA = 'db7f3fb29c057210d4467628b9fcf55e9b862415f206273a7a619580f342faec'
WORK = L / 'bank-appearance-oct24-v1'
CARDS = {'053-054-closure': 'croisement03-bank-053-054-closure-fill-input', 'group-094': 'croisement03-bank-group-094-fill-input',
         'group-095': 'croisement03-bank-group-095-fill-input', 'group-096': 'croisement03-bank-group-096-fill-input',
         'group-097': 'croisement03-bank-group-097-fill-input'}
COMMON = ('Avoid broad painted stripes, flat blank patches, streaks and high-contrast white highlights. Do not add new objects, vegetation, '
          'plants, sky or background details. Preserve every silhouette, position and all eight views exactly. Keep the lighting from the '
          'aligned solid reference.')
SUFFIX = {
    '053-054-closure': ('The top row shows four views of one rock bank alone, the bottom row four views of a neighbouring rock bank alone. '
                        'Complete only the untextured gray surfaces with weathered tan and grey stone with moss that continues the visible '
                        'textured stone of the same bank in the same row (its colour, value, grain and scale). ' + COMMON),
    'mass': ('All eight views show the same untextured gray earth-and-rock bank mass alone. Texture the whole mass with weathered tan and '
             'grey rock, packed earth and patches of moss in the style, colour, value, grain and scale of a painted medieval forest '
             'level, consistent across all eight views, with rock faces on the steep flanks and earth with moss on the flatter top. ' + COMMON)}
WATCH_RSS = 4 * 1024 ** 3


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def rss_tree(pid):
    total = 0
    for d in Path('/proc').iterdir():
        if not d.name.isdigit():
            continue
        try:
            st = (d / 'stat').read_text().split()
            if int(d.name) == pid or int(st[3]) == pid:
                total += int((d / 'statm').read_text().split()[1]) * 4096
        except (OSError, IndexError, ValueError):
            pass
    return total


def main(key):
    card = CARDS[key]
    D = WORK / key
    E = D / 'experiment'
    run = D / 'generation-run.json'
    assert not run.exists() and not E.exists(), 'Already generated; one generation per approved input'
    assert sha(FI / 'gallery-v1/manifest.json') == GALLERY_SHA
    receipt = json.loads(RECEIPT.read_text())
    assert receipt['gallery_manifest_sha256'] == GALLERY_SHA and next(c for c in receipt['cards'] if c['id'] == card)['decision'] == 'APPROVED'
    assert receipt['paid_generation'].startswith('APPROVED')
    gallery = json.loads((FI / 'gallery-v1/manifest.json').read_text())
    gcard = next(c for c in gallery['cards'] if c['id'] == card)
    packet = WT / 'level-editor' / gcard['packet']
    files = gcard['packet_files']
    assert sorted(str(p.relative_to(packet)) for p in packet.rglob('*') if p.is_file()) == sorted(files), 'packet file set'
    for rel, h in files.items():
        assert sha(packet / rel) == h, rel
    assert files['views.json'] == gcard['views_json_sha256']
    E.mkdir(parents=True)
    for rel in files:
        (E / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(packet / rel, E / rel)
        assert sha(E / rel) == files[rel]
    views = json.loads((E / 'views.json').read_text())
    revision = hashlib.sha256(json.dumps(views['models'], sort_keys=True).encode()).hexdigest()
    approval = dict(status='approved', approved_by='user', decided_by='root under the user delegation of 2026-10-24',
                    authority=receipt['authority'], asset_ids=views['asset_ids'], card=card,
                    scope='fill input for ONE texture generation; appearance not approved', geometry_revision=revision, models=views['models'],
                    input_sha256=sha(E / 'input.png'), mask_sha256=sha(E / 'mask.png'), solid_sha256=sha(E / 'solid.png'),
                    lighting_sha256=sha(E / 'solid.png'), views_json_sha256=sha(E / 'views.json'),
                    source_decision=dict(receipt=str(RECEIPT), receipt_sha256=sha(RECEIPT), gallery_manifest_sha256=GALLERY_SHA,
                                         packet=str(packet), packet_files=files), texture_approval='pending')
    (E / 'approval.json').write_text(json.dumps(approval, indent=2) + '\n')
    assert shutil.disk_usage(WT).free >= 10 * 1024 ** 3
    suffix = SUFFIX[key] if key in SUFFIX else SUFFIX['mass']
    argv = ['node', 'level-editor/pipeline/src/refinement/generate-textures.ts', str(E), '--generate', '--provider', 'openrouter',
            '--prompt-variant', 'short', '--no-mask', '--lighting-reference', str(E / 'solid.png'), '--prompt-suffix', suffix]
    env = dict(os.environ, NODE_USE_ENV_PROXY='1')
    started = time.time()
    out, err = open(D / 'generation-stdout.log', 'w'), open(D / 'generation-stderr.log', 'w')
    p = subprocess.Popen(argv, cwd=WT, env=env, stdout=out, stderr=err)
    peak = 0
    while p.poll() is None:
        peak = max(peak, rss_tree(p.pid))
        if peak > WATCH_RSS:
            p.kill()
            raise SystemExit('RSS watchdog killed the generation')
        if time.time() - started > 1800:
            p.kill()
            raise SystemExit('timeout')
        time.sleep(1)
    out.close(); err.close()
    g = E / 'generation-short-no-mask-with-lighting-openrouter'
    record = dict(card=card, returncode=p.returncode, started=started, seconds=round(time.time() - started, 1), cwd=str(WT), argv=argv,
                  env_added={'NODE_USE_ENV_PROXY': '1'}, key='read by pipeline from level-editor/.env; not recorded', peak_rss_bytes=peak,
                  approval_json_sha256=sha(E / 'approval.json'), input_sha256=sha(E / 'input.png'), mask_sha256=sha(E / 'mask.png'),
                  lighting_sha256=sha(E / 'solid.png'), receipt=str(RECEIPT), receipt_sha256=sha(RECEIPT), packet=str(packet))
    if (g / 'generation.json').exists():
        gen = json.loads((g / 'generation.json').read_text())
        record.update(generation_json_sha256=sha(g / 'generation.json'), model=gen.get('model'), provider=gen.get('provider'),
                      maskSent=gen.get('maskSent'), cache=gen.get('cache'),
                      raw_sha256=sha(g / 'generated-raw.png') if (g / 'generated-raw.png').exists() else None)
        cache = Path(gen['cache']) if gen.get('cache') else None
        if cache and (cache / 'response.json').exists():
            resp = json.loads((cache / 'response.json').read_text())
            record['usage'] = resp.get('body', {}).get('usage') if isinstance(resp, dict) else None
            record['response_status'] = resp.get('status')
    run.write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps({k: record.get(k) for k in ('card', 'returncode', 'seconds', 'model', 'raw_sha256', 'usage', 'peak_rss_bytes')}))
    return p.returncode


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
