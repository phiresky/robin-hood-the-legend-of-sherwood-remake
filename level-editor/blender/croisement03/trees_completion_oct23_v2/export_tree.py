"""Export one restored Tree02-09 wood model as a private editor asset (crown policy W: wood only).

Adapted from restart2_export_approved_tree25_cluster_v2.py (same library export_asset_library call and
geometry/appearance-unchanged guards). The 'Croisement03 Working' collection holds only the wood objects
(prepare_wood.py), so the frame-0 crown objects are not exported at all (approved crown policy W).
If a mesh carries the 'Source ownership' colour attribute it is made the active/render attribute
(metadata only), as in the Tree25 recipe. Never saves the input.
Holds ONE shared FIFO render slot; run under prlimit --as=8589934592.
blender --background --factory-startup --python export_tree.py -- <tree 2..9>
"""
import sys, json, shutil
from pathlib import Path
import bpy
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
sys.path[:0] = [str(ROOT / 'level-editor/refinement'), str(ROOT / 'level-editor/refinement/blender')]
from render_slots import acquire, release
from export_editor import export_asset_library
from refinement_workspace import _geometry
from evidence_io import sha, write_json
V2 = Path(__file__).resolve().parents[1]
RHP = ROOT / 'level-editor/work/active/croisement03/baseline/Croisement03.rhp.json'


def main():
    tree = int(sys.argv[sys.argv.index('--') + 1]); assert tree in range(2, 10); asset = f'croisement03-tree-{tree:02}'
    B = V2 / 'trees' / f'tree{tree:02}'; source = B / 'wood-input/source-restored-fill-v1/worker.blend'
    transfer = json.loads((source.parent / 'transfer.json').read_text()); assert sha(source) == transfer['model_sha256']
    guard = json.loads((B / 'firsthit-filled/firsthit.json').read_text()); assert guard['status'].startswith('PASS') and guard['candidate_sha256'] == sha(source)
    out = B / 'export-v1'; assert not out.exists(); assert shutil.disk_usage(ROOT).free > 11 * 1024**3
    acquire()
    try:
        avail = int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))) * 1024
        assert avail >= 11 * 1024**3, 'RAM reserve'
        bpy.ops.wm.open_mainfile(filepath=str(source))
        working = bpy.data.collections['Croisement03 Working']
        objects = [o for o in working.objects if o.type == 'MESH' and o.get('asset_group') == asset and not o.hide_render]
        assert objects and all(o.get('source_node') for o in objects)
        others = [o for o in working.objects if o.type == 'MESH' and o not in objects]; assert not others, [o.name for o in others]
        catalog = json.loads(((V2 / 'catalog/catalog-tree05-owner-mapping.json') if tree == 5 else (ROOT / 'level-editor/work/active/croisement03/catalog.json')).read_text())
        group = next(g for g in catalog['groups'] if g['id'] == asset)
        names = {(f"building-{p['obstacle']:03}" if 'obstacle' in p else p['node']): p['name'] for p in group['parts']}
        before = {o.name: _geometry(o, protect_appearance=True) for o in objects}; out.mkdir(); selectors = []; naming = []
        for o in objects:
            o['asset_name'] = group['name']; o['part_name'] = names[o['source_node']]; naming.append(dict(object=o.name, asset_name=group['name'], part_name=o['part_name']))
        for o in objects:
            attr = o.data.color_attributes.get('Source ownership')
            if attr is not None:
                i = list(o.data.color_attributes).index(attr); o.data.color_attributes.active_color_index = i; o.data.color_attributes.render_color_index = i
                selectors.append(dict(object=o.name, active_color_index=i))
        assert before == {o.name: _geometry(o, protect_appearance=True) for o in objects}
        result = export_asset_library('Croisement03', out / 'assets', RHP, asset_ids=[asset])
        assert before == {o.name: _geometry(o, protect_appearance=True) for o in objects}; assert sha(source) == transfer['model_sha256']
        write_json(out / 'export-proof.json', dict(status='Private wood-only export of the restored model; appearance approval pending', model_sha256=sha(source),
            export=result, geometry_and_appearance_unchanged=True, crown_policy='W (wood only; crown objects not in the working collection, not exported)',
            ownership_selectors=selectors, metadata_names=naming, source_objects=[dict(name=o.name, source_node=o.get('source_node'), asset_group=o.get('asset_group')) for o in objects],
            files={str(p.relative_to(out)): sha(p) for p in out.rglob('*') if p.is_file()}))
        print('EXPORT_OK', out)
    finally:
        release()


if __name__ == '__main__':
    main()
