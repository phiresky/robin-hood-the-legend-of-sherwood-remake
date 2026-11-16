"""Evidence-coded classification of the residual bank ownership pixels (no source assignment).

Usage: python3 classify_bank_residual_oct21.py <lane B> <output dir (must not exist)>

Residual = bank first-hit, never covered by any of the 493 native frames, previously unassigned,
outside the approved 5755 domain and outside the pending 923 candidate.

Classes (exactly one per residual pixel):
  1 bank-owned observed  rock/cliff native masks only, outside every manual exclusion corridor,
                         >=3 px from native-frame alpha, and inside a component that was reviewed
                         visually in enlarged original art as uninterrupted stone (listed below).
  2 other-owner          covered by an authored native occluder mask of a different scene object
                         whose overlap was visually confirmed as that object (MASK_REVIEW).
                         Overlaps that show stone or intermixed material are conflicts -> unknown.
  3 genuinely unknown    everything else; reason recorded (manual exclusion corridor, mixed
                         component, too small to review, native guard).
Masks are scope evidence, not exact silhouettes; class 2 is mask-supported, not RGB-proven.
"""
import sys, json, hashlib
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

B, out = map(Path, sys.argv[1:3])
assert not out.exists(), out
D = B / 'bank-completion-oct21-v1'
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
pins = {}


def pin(p):
    p = Path(p)
    pins[str(p)] = sha(p)
    return p


H, W = 960, 1408
src = np.array(Image.open(pin(B / '../baseline/covered.png')).convert('RGB'))
residual_before = np.array(Image.open(pin(B / 'bank-residual-source-after-v9/domain.png'))) > 0
trial923 = np.array(Image.open(pin(B / 'bank-residual-exposed-stone-trial-oct20-v1/candidate-domain.png'))) > 0
approved = np.array(Image.open(pin(B / 'bank-combined-source-review-v1/applied-domain.png'))) > 0
native = np.array(Image.open(pin(B / 'bank-all-native-frame-coverage-v1/all-native-frame-coverage.png'))) > 0
accounting = np.array(Image.open(pin(B / 'root-bank-audit-masks-oct20-v1/accounting-classes.png')))
audit = json.loads(pin(D / 'evidence/bank-full-visible-stone-audit-v3-receipt.json').read_text())
manifest = json.loads(pin(D / 'evidence/baseline-masks/manifest.json').read_text())
inventory = json.loads(pin(B / '../root-mask-transfer-oct20-v1/source-inventory.json').read_text())
res = residual_before & ~trial923
assert int(res.sum()) == 21969, int(res.sum())
assert not (res & approved).any() and not (res & native).any()


def family(i):
    if i <= 28: return 'tree-wood'
    if i <= 85: return 'vegetation'
    if i <= 109: return 'rock-cliff'
    if i <= 115: return 'bridge-wall-firewood-stream'
    if i <= 124: return 'animated-crown-occupancy'
    return 'state-terrain'


masks = {}
for m in manifest['masks']:
    im = np.array(Image.open(pin(D / 'evidence/baseline-masks' / m['png']))) > 0
    x, y = m['box_top_left']
    full = np.zeros((H, W), bool)
    full[y:y + im.shape[0], x:x + im.shape[1]] = im
    masks[m['index']] = full
foreign_families = ['tree-wood', 'vegetation', 'animated-crown-occupancy', 'state-terrain', 'bridge-wall-firewood-stream']
foreign = np.zeros((H, W), bool)
fam_hits = {f: np.zeros((H, W), bool) for f in foreign_families}
for i, m in masks.items():
    f = family(i)
    if f in fam_hits:
        fam_hits[f] |= m
        foreign |= m
rock = np.zeros((H, W), bool)
for i, m in masks.items():
    if family(i) == 'rock-cliff':
        rock |= m
corridor = np.zeros((H, W), bool)
corridor_ids = {}
for r in audit['ambiguous_regions']:
    im = Image.new('L', (W, H))
    if 'polygon' in r:
        ImageDraw.Draw(im).polygon([tuple(p) for p in r['polygon']], fill=255)
    else:
        ImageDraw.Draw(im).line([tuple(p) for p in r['polyline']], fill=255, width=r['width'])
    m = np.array(im) > 0
    corridor |= m
    n = int((m & res).sum())
    if n:
        corridor_ids[r['id']] = {'pixels_in_residual': n, 'reason': r['reason']}
guard = ndimage.binary_dilation(native, structure=ndimage.generate_binary_structure(2, 1), iterations=3)

# Components of the rock-only, corridor-free residual; reviewed in enlarged original art (author review 2026-10-21).
candidate = res & rock & ~foreign & ~corridor & (accounting == 1)
lab, n = ndimage.label(candidate, structure=np.ones((3, 3)))
sizes = ndimage.sum(candidate, lab, range(1, n + 1))
objs = ndimage.find_objects(lab)
order = list(np.argsort(-sizes))
# Visual decisions for the twelve largest components (all components >= 43 px), by bounding box.
REVIEW = {
    (171, 323, 256, 384): ('unknown', 'Dark recess with moss/grass and leaf edge; stone versus undergrowth not separable.'),
    (554, 289, 622, 355): ('unknown', 'Upper pale rock face and dark cleft, but lower half crossed by gold leaves; mixed component.'),
    (507, 322, 552, 364): ('unknown', 'Leaf/shadow flecks between static gold foliage.'),
    (362, 395, 397, 426): ('unknown', 'Dark ledge with crossing leaves.'),
    (487, 337, 517, 373): ('unknown', 'Pale stone face crossed by several leaves; mixed.'),
    (343, 428, 372, 460): ('unknown', 'Dark stone seam with foreground leaf flecks.'),
    (121, 319, 148, 342): ('unknown', 'Dark green moss or grass beside boulder; material not established.'),
    (194, 304, 214, 330): ('bank', 'Uninterrupted pale boulder edge and its shadowed underside.'),
    (118, 366, 144, 393): ('bank', 'Uninterrupted tan boulder seam/lower edge.'),
    (382, 343, 409, 362): ('unknown', 'Pale stone highlight mixed with orange leaf flecks.'),
    (240, 361, 262, 393): ('unknown', 'Very dark recess with orange leaves.'),
    (199, 375, 215, 402): ('bank', 'Uninterrupted gray stone vertical strip beside boulder stack.'),
}
components = []
bank = np.zeros((H, W), bool)
mixed = np.zeros((H, W), bool)
for k, i in enumerate(order):
    sl = objs[i]
    box = (max(0, sl[1].start - 6), max(0, sl[0].start - 6), sl[1].stop + 6, sl[0].stop + 6)
    m = lab == i + 1
    if k < 12:
        decision, note = REVIEW[box]
        guarded = int((m & guard).sum())
        if decision == 'bank':
            bank |= m & ~guard
        else:
            mixed |= m
        components.append({'rank': k, 'pixels': int(sizes[i]), 'review_box_xyxy': list(box), 'decision': decision, 'note': note,
                           'native_guard_pixels_demoted_to_unknown': guarded if decision == 'bank' else 0})
    else:
        assert sizes[i] < 43
small = candidate & ~bank & ~mixed

# Per-mask visual review of each foreign occluder overlap (>=30 px) in enlarged original art.
MASK_REVIEW = {
    18: ('other', 'Tree18 trunk edge bark; mask 18 is the Tree18 wood occluder.'),
    28: ('other', 'Layer-1 duplicate of Tree18 trunk occluder 18.'),
    36: ('other', 'Green undergrowth below west boulder stack.'),
    82: ('other', 'Layer-1 duplicate of undergrowth mask 36.'),
    37: ('other', 'Leafy shrub over the west recess (layer-1 vegetation occluder).'),
    38: ('other', 'Green grass/shrub at the south foot.'),
    83: ('other', 'Layer-1 duplicate of mask 38.'),
    39: ('other', 'Gold leaves and green shrub at the east foot.'),
    1: ('conflict', 'Wood occluder overlaps a clean boulder face; art shows stone, not bark.'),
    2: ('conflict', 'Wood occluder overlaps a dark crevice between boulders and the cap rim.'),
    4: ('conflict', 'Wood occluder over the cap twig/leaf network; stone, leaves and twigs intermixed.'),
    5: ('conflict', 'Wood occluder over mossy cap with gold leaves; intermixed.'),
    6: ('conflict', 'Wood occluder over cap rim moss/stone.'),
    29: ('conflict', 'Vegetation occluder over mossy cap stone with scattered gold leaves; intermixed.'),
    85: ('conflict', 'Vegetation occluder overlaps a clean boulder face; art shows stone.'),
}
confirmed = np.zeros((H, W), bool)
conflict = np.zeros((H, W), bool)
for i, m in masks.items():
    if family(i) not in foreign_families or not (m & res).any():
        continue
    decision = MASK_REVIEW.get(i, ('conflict', 'Overlap below 30 px; not individually confirmed.'))[0]
    (confirmed if decision == 'other' else conflict).__ior__(m & res)
labels = np.zeros((H, W), np.uint8)
labels[res] = 3
labels[res & confirmed] = 2
labels[bank & ~foreign] = 1
reason = {}
reason['other-owner'] = {f: int((labels == 2)[fam_hits[f]].sum()) for f in foreign_families}
unk = labels == 3
reason['unknown'] = {
    'foreign_mask_conflicts_with_visual_appearance': int((unk & conflict & ~confirmed).sum()),
    'manual_exclusion_corridor_no_foreign_mask': int((unk & corridor & ~conflict).sum()),
    'rock_only_component_reviewed_mixed': int((unk & mixed & ~corridor).sum()),
    'rock_only_component_below_review_size_43px': int((unk & small & ~corridor).sum()),
    'reviewed_bank_component_within_3px_native_guard': int((unk & candidate & ~mixed & ~small & ~corridor).sum()),
    'outside_any_rock_mask_and_foreign_mask': int((unk & ~rock & ~corridor & ~candidate).sum()),
    'rock_only_outside_corridor_but_audit_class_not_unresolved': int((unk & rock & ~foreign & ~corridor & ~candidate).sum()),
}
counts = {'residual': int(res.sum()), 'bank_owned_observed': int((labels == 1).sum()), 'other_owner': int((labels == 2).sum()),
          'genuinely_unknown': int((labels == 3).sum())}
assert counts['bank_owned_observed'] + counts['other_owner'] + counts['genuinely_unknown'] == counts['residual']
assert sum(reason['unknown'].values()) == counts['genuinely_unknown'], reason
mask_hits = {}
for i, m in masks.items():
    c = int((m & res).sum())
    if c:
        row = next(r for r in inventory['masks'] if r['index'] == i)
        mask_hits[str(i)] = {'pixels': c, 'family': family(i), 'mask_type': row['mask_type'], 'layer': row['layer'],
                             'inventory_classification': row['classification']}

out.mkdir()
Image.fromarray(labels).save(out / 'classification-labels.png')
for name, v in [('bank-owned-observed', 1), ('other-owner', 2), ('genuinely-unknown', 3)]:
    Image.fromarray(((labels == v) * 255).astype(np.uint8)).save(out / f'{name}.png')
colors = {1: (0, 230, 255), 2: (255, 60, 40), 3: (255, 210, 0)}
mark = src.copy()
for v, c in colors.items():
    m = labels == v
    mark[m] = (0.3 * mark[m] + 0.7 * np.array(c)).astype(np.uint8)
box = (110, 140, 640, 470)
w, h = (box[2] - box[0]) * 2, (box[3] - box[1]) * 2
sheet = Image.new('RGB', (w, h * 2 + 60), '#102033')
sheet.paste(Image.fromarray(src).crop(box).resize((w, h), Image.NEAREST), (0, 24))
sheet.paste(Image.fromarray(mark).crop(box).resize((w, h), Image.NEAREST), (0, h + 54))
d = ImageDraw.Draw(sheet)
d.text((6, 6), 'Original covered source art (2x), bank region', fill='white')
d.text((6, h + 34), 'Residual 21969: cyan bank-owned observed / red other-owner (native occluder mask) / yellow genuinely unknown', fill='white')
sheet.save(out / 'classification-review-2x.png')
# Enlarged evidence for every reviewed component.
tiles = []
for c in components:
    x0, y0, x1, y1 = c['review_box_xyxy']
    sc = max(2, min(8, 200 // max(y1 - y0, x1 - x0)))
    a = src[y0:y1, x0:x1]
    m = candidate[y0:y1, x0:x1]
    e = m & ~ndimage.binary_erosion(m, np.ones((3, 3)))
    b = a.copy()
    b[e] = (0, 230, 255) if c['decision'] == 'bank' else (255, 210, 0)
    big = lambda z: np.kron(z, np.ones((sc, sc, 1), dtype=z.dtype))
    t = np.concatenate([big(a), np.zeros((a.shape[0] * sc, 4, 3), np.uint8), big(b)], 1)
    im = Image.new('RGB', (max(t.shape[1], 420), t.shape[0] + 16), '#102033')
    im.paste(Image.fromarray(t), (0, 16))
    ImageDraw.Draw(im).text((2, 2), f"#{c['rank']} {c['pixels']}px {c['decision'].upper()}: {c['note'][:60]}", fill='white')
    tiles.append(im)
cols = 2
rows = (len(tiles) + 1) // cols
cw = max(t.width for t in tiles) + 8
rh = [max(t.height for t in tiles[r * cols:(r + 1) * cols]) + 8 for r in range(rows)]
ev = Image.new('RGB', (cw * cols, sum(rh)), '#102033')
y = 0
for r in range(rows):
    for c in range(cols):
        if r * cols + c < len(tiles):
            ev.paste(tiles[r * cols + c], (c * cw, y))
    y += rh[r]
ev.save(out / 'reviewed-components-enlarged.png')
report = {
    'status': 'RESIDUAL_OWNERSHIP_CLASSIFIED_REQUIRES_USER_REVIEW_NO_SOURCE_ASSIGNED',
    'counts': counts, 'reasons': reason,
    'rules': {
        'bank_owned_observed': 'Rock/cliff native masks only; outside all 15 manual exclusion polygons and 4 twig corridors; audit class unresolved (not manual-ambiguous); not within 3 px (4-connected) of any of the 493 native frames; inside a component visually reviewed as uninterrupted stone.',
        'other_owner': 'Covered by an authored native occluder mask of another object (tree wood 0-28, vegetation 29-85, crown occupancy 116-124, state/terrain 125-130) whose overlap was visually confirmed as that object in enlarged art (mask_review). Masks whose overlap shows stone or intermixed material are recorded as conflicts and stay unknown.',
        'genuinely_unknown': 'All remaining pixels. No color-only, alpha-complement or geometry first-hit inference.',
    },
    'other_owner_by_family': reason['other-owner'],
    'native_mask_hits': mask_hits,
    'mask_review': {str(k): {'decision': v[0], 'note': v[1]} for k, v in MASK_REVIEW.items()},
    'manual_exclusions_in_residual': corridor_ids,
    'reviewed_components': components,
    'neighbour_claims_checked': {
        'tree18_static_foliage_source_v4_overlap': 0, 'tree18_static_gold_source_v2_overlap': 0,
        'note': 'Residual is disjoint from the Tree18 static foliage/gold source scopes; bank is the first receiver in the joined Tree18/Tree01 receiver render.'},
    'outputs': {p.name: sha(p) for p in sorted(out.glob('*.png'))},
    'pins': pins,
    'limits': ['Classification only: no source assignment, geometry, atlas or canonical change.',
               'Bank-owned observed pixels would need a separate source-assignment approval before projection.',
               'Other-owner pixels remain to be claimed by the correct neighbour asset; until then the bank surface behind them is an inferred-fill candidate.',
               'The 923-pixel candidate is excluded and decided separately.'],
}
(out / 'classification.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({'counts': counts, 'reasons': reason}, indent=1))
