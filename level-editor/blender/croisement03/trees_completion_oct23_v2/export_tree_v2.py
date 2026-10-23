"""Export one restored, appearance-APPROVED Tree02-09 wood model with its layered dual-UV bark (crown policy W).

Replaces export_tree.py (v1), whose export_asset_library path kept only the first texture of the restored
mix-shader material, i.e. the native bark samples without the approved inferred bark. Follows the
trio/tree10-11 exact-export recipe instead: restart2_adjacent_export_composite_v2.flatten_normal_gate on each
wood object (barycentric subdivision only), export_editor single model.glb, finalize_document; the
descriptor is the export report's asset (as restart2_trio_metadata_parity.mjs uses). Wood only: the frame-0
crown objects are not in the working collection. Verifies the exported images contain the restored
inferred-bark atlas and the original native bark pixel-exact. Never saves the input.
Holds ONE shared FIFO render slot; run under prlimit --as=8589934592.
blender --background --factory-startup --python export_tree_v2.py -- <tree 2..9>
"""
import sys, json, shutil, struct, io, hashlib
from pathlib import Path
import bpy, numpy as np
from PIL import Image
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
sys.path[:0] = [str(ROOT / 'level-editor/blender/croisement03'), str(ROOT / 'level-editor/refinement'), str(ROOT / 'level-editor/refinement/blender')]
from render_slots import acquire, release
from export_editor import export_editor
from evidence_io import sha, write_json
from restart2_adjacent_export_composite_v2 import flatten_normal_gate, finalize_document
V2 = Path(__file__).resolve().parents[1]
APPROVAL = V2 / 'gallery/user-approval-oct23-v2.json'


def glb_images(path):
    raw = Path(path).read_bytes(); n = struct.unpack_from('<I', raw, 12)[0]; doc = json.loads(raw[20:20 + n]); off = 20 + n; bl = struct.unpack_from('<I', raw, off)[0]; b = raw[off + 8:off + 8 + bl]
    out = []
    for im in doc.get('images', []):
        bv = doc['bufferViews'][im['bufferView']]; o = bv.get('byteOffset', 0)
        out.append(np.array(Image.open(io.BytesIO(b[o:o + bv['byteLength']])).convert('RGBA')))
    return doc, out


def main():
    tree = int(sys.argv[sys.argv.index('--') + 1]); assert tree in range(2, 10); asset = f'croisement03-tree-{tree:02}'
    ap = json.loads(APPROVAL.read_text()); assert next(c for c in ap['cards'] if c['id'] == f'croisement03-tree{tree:02}-wood-appearance')['decision'] == 'APPROVED'
    man = json.loads((V2 / 'gallery/manifest.json').read_text()); assert ap['gallery_manifest_sha256'] == sha(V2 / 'gallery/manifest.json')
    card = next(c for c in man['cards'] if c['id'] == f'croisement03-tree{tree:02}-wood-appearance')
    B = V2 / 'trees' / f'tree{tree:02}'; source = B / 'wood-input/source-restored-fill-v1/worker.blend'
    assert sha(source) == next(m['sha256'] for m in card['models'] if m['path'].endswith('worker.blend')), 'Approved appearance bytes differ'
    out = B / 'export-v2'; assert not out.exists(); assert shutil.disk_usage(ROOT).free > 11 * 1024**3
    acquire()
    try:
        avail = int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))) * 1024
        assert avail >= 11 * 1024**3, 'RAM reserve'
        bpy.ops.wm.open_mainfile(filepath=str(source)); scene = bpy.data.scenes['Croisement03 Refinement']; bpy.context.window.scene = scene
        working = bpy.data.collections['Croisement03 Working']
        wood = [o for o in working.objects if o.type == 'MESH' and o.get('asset_group') == asset and not o.hide_render]
        assert wood and not [o for o in working.objects if o.type == 'MESH' and o not in wood]
        catalog = json.loads(((V2 / 'catalog/catalog-tree05-owner-mapping.json') if tree == 5 else (ROOT / 'level-editor/work/active/croisement03/catalog.json')).read_text())
        group = next(g for g in catalog['groups'] if g['id'] == asset)
        names = {(f"building-{p['obstacle']:03}" if 'obstacle' in p else p['node']): p['name'] for p in group['parts']}
        expected = {}
        for o in wood:
            for m in o.data.materials:
                for n in m.node_tree.nodes:
                    if n.type == 'TEX_IMAGE' and n.image:
                        W, H = n.image.size; px = np.asarray(n.image.pixels[:], np.float32).reshape(H, W, 4)[::-1]
                        expected[n.image.name] = np.rint(np.clip(px, 0, 1) * 255).astype(np.uint8)
        records = [flatten_normal_gate(o) for o in wood]
        for o in wood: o['asset_name'] = group['name']; o['part_name'] = names[o['source_node']]; o.hide_render = False
        out.mkdir(); report = export_editor('Croisement03', out / 'model.glb', asset_id=asset)
        raw = (out / 'model.glb').read_bytes(); length, kind = struct.unpack_from('<II', raw, 12); doc = json.loads(raw[20:20 + length]); finalize_document(doc)
        encoded = json.dumps(doc, separators=(',', ':')).encode(); encoded += b' ' * (-len(encoded) % 4); tail = raw[20 + length:]
        (out / 'model.glb').write_bytes(struct.pack('<III', 0x46546c67, 2, 20 + len(encoded) + len(tail)) + struct.pack('<II', len(encoded), kind) + encoded + tail)
        doc2, images = glb_images(out / 'model.glb')
        found = {name: any(im.shape == arr.shape and np.array_equal(im, arr) for im in images) for name, arr in expected.items()}
        assert all(found.values()), ('Exported images differ from the approved restored images', found)
        assert sha(source) == next(m['sha256'] for m in card['models'] if m['path'].endswith('worker.blend'))
        write_json(out / 'report.json', dict(status='Approved wood appearance exported with layered dual-UV bark; runtime review in the editor packet',
            source_sha256=sha(source), model_sha256=sha(out / 'model.glb'), approval=str(APPROVAL), approval_sha256=sha(APPROVAL), card=card['id'],
            records=records, export=report, images_exact=found, texcoords=sorted({k for m in doc2['meshes'] for p in m['primitives'] for k in p['attributes']}),
            crown_policy='W (wood only)'))
        print('EXPORT_V2_OK', out, json.dumps(found))
    finally:
        release()


if __name__ == '__main__':
    main()
