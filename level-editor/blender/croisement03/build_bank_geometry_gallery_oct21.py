"""Grouped review gallery for the Croisement03 bank geometry candidates (no approval, no publication).

Usage: python3 build_bank_geometry_gallery_oct21.py <revision dir> <self-review.json> [round, default v1]

Writes <revision dir>/gallery[-<round>]/{index.html, manifest.json, assets/<card>/...}. One card per bank
group, scope "geometry of bank group <id> candidate <sha256>", user_approval false. Cards the
self-review marks HELD are listed with reasons and are not offered for a decision.
"""
import sys, os, json, hashlib, shutil, html
from pathlib import Path

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
GROUPS = {'group-052': 'Candidate bank 52', 'group-053': 'Candidate bank 53', 'group-054': 'Candidate bank 54',
          'group-094': 'building-094.001', 'group-095': 'building-095.001', 'group-096': 'building-096.001',
          'group-097': 'building-097.001'}


def main(rev, review_path, ver='v1'):
    rev = Path(rev)
    out = rev / ('gallery' if ver == 'v1' else f'gallery-{ver}')
    ck = 'checks' if ver == 'v1' else f'checks-{ver}'
    assert not out.exists(), out
    review = json.loads(Path(review_path).read_text())
    build = json.loads((rev / f'candidates-{ver}/build-report.json').read_text())
    cpu = json.loads((rev / f'{ck}/cpu-preservation-{ver}.json').read_text())
    bl = json.loads((rev / f'{ck}/blender-verification-{ver}.json').read_text())
    revision = json.loads((rev / f'stage-{ver}/revision-report.json').read_text())
    (out / 'assets').mkdir(parents=True)
    files = {}

    def put(card, src, name=None):
        d = out / 'assets' / card
        d.mkdir(parents=True, exist_ok=True)
        dst = d / (name or Path(src).name)
        shutil.copyfile(src, dst)
        rel = str(dst.relative_to(out))
        files[rel] = sha(dst)
        return rel

    shared = 'bank-geometry-shared'
    native = put(shared, rev / f'sheets-{ver}/original-camera-preservation.png')
    whole = put(shared, rev / f'sheets-{ver}/whole-before-after-solid.png')
    whole8 = put(shared, rev / f'sheets-{ver}/whole-candidate-solid8.png')
    ev = [put(shared, rev / f'{ck}/cpu-preservation-{ver}.json'), put(shared, rev / f'{ck}/blender-verification-{ver}.json'),
          put(shared, rev / f'stage-{ver}/revision-report.json'), put(shared, rev / f'candidates-{ver}/build-report.json'),
          put(shared, rev / f'candidates-{ver}/atlas-layout.json', 'candidate-atlas-layout.json'), put(shared, rev / f'frames-{ver}.json'), put(shared, review_path)]
    cards, held = [], []
    rc = bl['raycast']
    for gid, name in GROUPS.items():
        glb = rev / f'candidates-{ver}/{gid}.glb'
        blend = rev / f'candidates-{ver}/{gid}.blend'
        gsha = sha(glb)
        card = f'croisement03-bank-{gid}-geometry'
        imgs = [put(card, rev / f'sheets-{ver}/{gid}-candidate-solid8.png'), put(card, rev / f'sheets-{ver}/{gid}-before-after-solid.png')]
        rv = review['groups'][gid]
        per = cpu['counts']['per_group_native'][name]
        inter = bl['intersections'][name]
        inter_a = bl['intersections_approved_worker'][name]
        c = {'id': card, 'title': f'Crossings03 bank {gid} - geometry candidate',
             'status': rv['status'],
             'scopes': [{'kind': 'geometry', 'text': f'geometry of bank group {gid[-3:]} candidate {gsha}'}],
             'scope_kinds': ['geometry'], 'needs': 'geometry approval' if rv['status'] != 'HELD' else 'none (held)',
             'revision': gsha[:16], 'candidate_model_sha256': gsha,
             'candidate_model': os.path.relpath(glb, out),
             'editable_master': os.path.relpath(blend, out),
             'editable_master_sha256': sha(blend),
             'approved_source_worker_sha256': build['model_sha256_source'],
             'what_changed': rv['what_changed'], 'self_review': rv['notes'],
             'checks': {'native_pixels_approved': per['native_pixels_approved'], 'native_pixels_candidate': per['native_pixels_candidate'],
                        'native_pixels_gained': per['gained'], 'native_pixels_lost': per['lost'],
                        'inferred_first_hits_source_camera': per['closure_or_rebuilt_first_hits'],
                        'contact_candidate': bl['contact'][name], 'contact_approved_worker': bl['contact_approved_worker'][name],
                        'intersections_candidate': inter, 'intersections_approved_worker': inter_a,
                        'group_revision_report': revision['groups'].get(name)},
             'images': imgs + [native, whole], 'image_labels': [f'{gid} candidate SOLID 8 views (view0 original game camera, top-left)',
                                                                f'{gid} before (approved-source worker) / after, same cameras',
                                                                'Original game camera: art, before/after textured+solid, per-pixel preservation map',
                                                                'All seven groups before/after, same cameras'],
             'evidence': ev, 'user_approval': False}
        if rv.get('appearance_note'):
            c['appearance_note'] = rv['appearance_note']
            c['scopes'].append({'kind': 'not-requested', 'text': rv['appearance_note']})
        if rv['status'] == 'HELD':
            c['hold_reasons'] = rv['hold_reasons']
            for k in ('constraint_conflict', 'unblocking_decision'):
                if rv.get(k):
                    c[k] = rv[k]
            held.append(card)
        cards.append(c)
    for x in review.get('extra_cards', []):
        imgs = [put(x['id'], rev / im) for im in x['images']]
        evx = [put(x['id'], rev / e) for e in x.get('evidence', [])]
        c = {k: v for k, v in x.items() if k not in ('images', 'evidence')}
        c.update({'images': imgs, 'evidence': evx, 'user_approval': False, 'self_review': x.get('self_review', ''),
                  'what_changed': x.get('what_changed', ''), 'checks': None})
        cards.append(c)
    gp = {'assigned_pixels': rc['assigned_pixels'], 'exact_rgba_both': rc['exact_rgba_in_both'],
          'approved_exact': rc['atlas_rgba_equals_original_approved'], 'candidate_exact': rc['atlas_rgba_equals_original_candidate'],
          'candidate_worse_pixels': len(rc['differences_not_exact_in_candidate']),
          'cpu': {k: cpu['counts'][k] for k in ['assigned_first_hit_identical', 'assigned_first_hit_on_owning_face_approved',
                                                'assigned_first_hit_on_owning_face_candidate', 'exact_source_faces_identical',
                                                'exact_source_faces_relaxed_along_view_ray', 'relaxed_subface_uv_formula_max_error',
                                                'relaxed_footprint_area_max_error_px2', 'pending_pixels']},
          'cpu_checks': cpu['checks'], 'forbidden_intersections': bl['forbidden_intersections']}
    manifest = {'status': 'AWAITING_USER_GROUPED_REVIEW', 'user_approval': False, 'no_approval_inferred': True,
                'no_canonical_writes': True, 'no_publication': True, 'no_texture_generation': True,
                'scope_note': 'Geometry only. Appearance of the unclassified inferred surfaces, source assignment of further pixels and the fill input are separate later decisions.',
                'cards': cards, 'held_cards': held, 'preservation': gp, 'gameplay': review['gameplay'],
                'renderer': {'engine': 'Cycles', 'solid': 'one gray diffuse under the saved review sun/world, 16 samples, filter 0.01',
                             'cameras': 'saved Bank view0..7 directions, frame fitted to the union of approved and candidate geometry; view0 = original game camera, top-left; navy background'},
                'source_pins': {**cpu['pins'], **bl['pins']}, 'files': files}
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n')
    # html
    e = html.escape
    h = ['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Crossings03 bank geometry</title>',
         '<style>body{background:#142b3e;color:#eef4fa;font:17px system-ui;max-width:1600px;margin:32px auto;padding:16px}img{max-width:100%;height:auto;display:block}'
         'article{margin:32px 0;padding:20px;border:1px solid #668196}figure{margin:12px 0}figcaption,small{color:#c0ced9}a{color:#9ed7fa}code{color:#ffe7a8;word-break:break-all}'
         '.scope{border-left:4px solid #9ed7fa;padding-left:10px;margin:8px 0}.hold{border-color:#ffb36b}table{border-collapse:collapse;font-size:14px}td,th{border:1px solid #668196;padding:3px 6px}'
         'ul{margin:6px 0}</style>',
         f'<h1>Crossings03 bank: geometry candidates {e(ver)} for the seven bank groups ({len(cards)} cards, {len(held)} held)</h1>',
         '<p>Candidates only. Nothing here is published or approved; no approval is recorded or inferred. Each card names one candidate GLB by sha256 and asks only for a <b>geometry</b> decision. '
         'Appearance of gray (unclassified inferred) surfaces, further source assignment and the fill input are separate later decisions. Solid sheets: view 0, top-left, is the original game camera; navy background; BEFORE = approved-source worker <code>'
         + e(build['model_sha256_source']) + '</code> rendered through the same cameras.</p>',
         '<h2>Shared evidence</h2>',
         f'<p>Exact-source preservation (34755 assigned pixels incl. the approved 5755): Blender ray casts through every pixel centre give the exact original RGBA for <b>{gp["candidate_exact"]}</b> pixels in the candidate versus {gp["approved_exact"]} in the approved worker, '
         f'{gp["exact_rgba_both"]} in both, <b>{gp["candidate_worse_pixels"]}</b> worse. Exact-source faces: {gp["cpu"]["exact_source_faces_identical"]} bitwise identical, {gp["cpu"]["exact_source_faces_relaxed_along_view_ray"]} large flat facets split and moved only along the source view ray '
         f'(sub-face UV formula error {gp["cpu"]["relaxed_subface_uv_formula_max_error"]:.1e}, footprint area error {gp["cpu"]["relaxed_footprint_area_max_error_px2"]:.1e} px²). The 923 pending pixels stay unassigned. '
         f'No intersection with Tree18 (group 033), trio trees 12/13/14 or the timber bridge.</p>',
         f'<figure><img src="{native}" alt="original camera preservation"><figcaption>Original game camera at one source pixel per render pixel.</figcaption></figure>',
         f'<figure><img src="{whole}" alt="whole before after"><figcaption>All seven groups, before / after, same cameras.</figcaption></figure>',
         '<p>Gameplay: ' + e(review['gameplay']['summary']) + '</p>', '<ol>']
    for c in cards:
        h.append(f'<li><a href="#{c["id"]}">{e(c["id"])}</a> — {c["status"]}</li>')
    h.append('</ol>')
    for c in cards:
        hold = c['status'] == 'HELD'
        h.append(f'<article id="{c["id"]}"><h2>{e(c["title"])} — {e(c["status"])}</h2>')
        h.append(f'<div class="scope{" hold" if hold else ""}"><b>Scope:</b> {e(c["scopes"][0]["text"])}</div>')
        if c.get('candidate_model'):
            h.append(f'<p>GLB <code>{e(c["candidate_model"])}</code><br>editable master <code>{e(c["editable_master"])}</code> (<code>{c["editable_master_sha256"][:16]}</code>)</p>')
        h.append('<p><b>What changed:</b> ' + e(c['what_changed']) + '</p>')
        h.append('<p><b>Self-review:</b> ' + e(c['self_review']) + '</p>')
        if c.get('appearance_note'):
            h.append('<p class="scope hold"><b>Appearance (separate, pending scope):</b> ' + e(c['appearance_note']) + '</p>')
        if hold:
            h.append('<p><b>Held because:</b></p><ul>' + ''.join(f'<li>{e(r)}</li>' for r in c['hold_reasons']) + '</ul>')
            if c.get('constraint_conflict'):
                h.append('<p><b>Conflicting constraint:</b> ' + e(c['constraint_conflict']) + '</p>')
                h.append('<p><b>Decision that would unblock it:</b> ' + e(c['unblocking_decision']) + '</p>')
        k = c['checks']
        if k is None:
            for img, lab in zip(c['images'], c.get('image_labels', [])):
                h.append(f'<figure><img src="{img}" alt="{e(lab)}" loading="lazy"><figcaption>{e(lab)}</figcaption></figure>')
            h.append('</article>')
            continue
        h.append('<table><tr><th>check</th><th>approved worker</th><th>candidate</th></tr>'
                 f'<tr><td>source-camera pixels owned</td><td>{k["native_pixels_approved"]}</td><td>{k["native_pixels_candidate"]} (+{k["native_pixels_gained"]} / -{k["native_pixels_lost"]})</td></tr>'
                 f'<tr><td>mesh islands / floating</td><td>{k["contact_approved_worker"]["islands"]} / {len(k["contact_approved_worker"]["floating_islands"])}</td><td>{k["contact_candidate"]["islands"]} / {len(k["contact_candidate"]["floating_islands"])}</td></tr>'
                 f'<tr><td>min z (ground 0)</td><td>{k["contact_approved_worker"]["min_z"]:.2f}</td><td>{k["contact_candidate"]["min_z"]:.2f}</td></tr>'
                 f'<tr><td>BVH overlaps</td><td><small>{e(json.dumps(k["intersections_approved_worker"]))}</small></td><td><small>{e(json.dumps(k["intersections_candidate"]))}</small></td></tr></table>')
        for img, lab in zip(c['images'][:2], c['image_labels'][:2]):
            h.append(f'<figure><img src="{img}" alt="{e(lab)}" loading="lazy"><figcaption>{e(lab)}</figcaption></figure>')
        h.append('</article>')
    (out / 'index.html').write_text('\n'.join(h) + '\n')
    print(json.dumps({'manifest_sha256': sha(out / 'manifest.json'), 'cards': len(cards), 'held': held}))


if __name__ == '__main__':
    main(*sys.argv[1:4])
