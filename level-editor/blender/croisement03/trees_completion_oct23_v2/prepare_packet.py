"""Round 2: bind the approved Tree02-09 wood geometry + approved fill-input card to the texture packet.

Adapted from level-editor/blender/croisement03/restart2_hub_prepare_fill_packet.py. Differences:
lane-local paths, guard = tools/firsthit.py (approved vs normalized, PASS required), the approved
fill-input card (user-approval-oct23-v1.json) is bound into the decision, and NO auxiliary
material references are added (the approved card names only the tree's own native samples).
python3 -I prepare_packet.py <tree 2..9>
"""
import sys, json, hashlib
from pathlib import Path
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
sys.path[:0] = [str(ROOT / 'level-editor/refinement'), str(ROOT / 'level-editor/refinement/blender')]
from prepare_texture_packet import prepare
from evidence_io import sha, write_json
B = ROOT / 'level-editor/work/active/croisement03/restart2'
V2 = Path(__file__).resolve().parents[1]


def main(number):
    assert number in range(2, 10)
    ASSET = f'croisement03-tree-{number:02}'; T = V2 / 'trees' / f'tree{number:02}'; CASE = T / 'wood-input'
    a = B / 'approved-hub-v17-v23-plus-two-v1'; archive = json.loads((a / 'verified-scope.json').read_text()); receipt = json.loads((a / 'user-approval.json').read_text())
    assert receipt['status'] == 'USER_APPROVED' and sha(a / 'user-approval.json') == archive['receipt_sha256']
    approval = archive['effective_assets'][ASSET]
    assert approval['scope'] == 'geometry' or approval.get('card_id') == 'geometry-croisement03-tree-02-shared-ridge-interface', approval['scope']
    norm = json.loads((CASE / 'normalization.json').read_text()); guard = json.loads((T / 'firsthit-normalized/firsthit.json').read_text())
    assert guard['status'].startswith('PASS') and guard['known_changes'] == 0 and guard['candidate_sha256'] == sha(CASE / 'normalized.blend') == norm['normalized_model_sha256']
    assert guard['approved_sha256'] == approval['model_sha256'] == norm['approved_model_sha256']
    fill = norm['fill_input_approval']; assert sha(fill['receipt']) == fill['sha256']
    workspace = CASE / 'asset'; validation = json.loads((workspace / 'validation.json').read_text()); assert validation['status'] == 'PASS'
    out = CASE / 'packet'; out.mkdir(exist_ok=False); evidence = {}

    def bind(key, p): evidence[key] = dict(path=str(p.resolve()), sha256=sha(p))
    for p in workspace.rglob('*'):
        if p.is_file() and p.suffix not in ('.blend', '.blend1'): bind('workspace/' + str(p.relative_to(workspace)), p)
    bind('model', workspace / 'model.blend')
    for p in [a / 'verified-scope.json', a / 'user-approval.json', Path(fill['receipt']), CASE / 'normalization.json', CASE / 'normalized.blend',
              T / 'firsthit-normalized/firsthit.json', T / 'firsthit-normalized/firsthit-comparison.png', CASE / 'prepared.json']:
        bind('guard/' + p.name if not p.is_relative_to(B) else 'guard/' + str(p.relative_to(B)), p)
    frames = json.loads((workspace / 'modified/views.json').read_text())
    for i, (p, h) in enumerate(sorted(frames['source_mask_evidence'].items())): assert sha(p) == h; bind('mask/' + str(i), Path(p))
    identity = dict(asset_id=ASSET, model_sha256=sha(workspace / 'model.blend'), evidence={k: v['sha256'] for k, v in evidence.items()})
    revision = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    item = dict(id=ASSET, workspace=str(workspace), status='ready-for-user', technical_eligible=True, generation_eligible=True, stored_material_validation='PASS',
                solid=str(workspace / 'modified/solid.png'), textured=str(workspace / 'modified/textured.png'),
                revision=dict(sha256=revision, model_sha256=identity['model_sha256'], evidence=evidence), approval_provenance=approval)
    decision = dict(asset_id=ASSET, scope='geometry', decision='approved', exact_user_text=receipt['user_message'], revision_sha256=revision,
                    original_review_revision=approval.get('review_revision', approval.get('card_id')), original_decision=str(a / 'verified-scope.json'),
                    fill_input_card=fill['card'], fill_input_receipt=fill['receipt'], fill_input_receipt_sha256=fill['sha256'],
                    translation=(f"Approved {ASSET} geometry contains these exact woody surfaces. Mechanical source-part join only; "
                                 f"{guard['known_bark_pixels']} visible bark and {guard['known_foliage_pixels']} crown first hits are exact in the normalized model. "
                                 f"Bark-fill input approved by card {fill['card']}; original known shader/RGBA restored over the inferred fill."))
    write_json(out / 'review-manifest.json', dict(version=1, items=[item])); write_json(out / 'decisions.json', dict(version=1, decisions=[decision]))
    result = prepare(out / 'review-manifest.json', ASSET, out / 'experiment', out / 'decisions.json'); write_json(out / 'prepared.json', result)
    print(out / 'experiment', result.get('editable_pixels'))


if __name__ == '__main__':
    assert len(sys.argv) == 2; main(int(sys.argv[1]))
