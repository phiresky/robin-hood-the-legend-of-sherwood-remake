"""Extract immutable body endpoint surfaces for correspondence construction."""
import argparse, hashlib, json, shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'level-editor/refinement'))
from render_slots import acquire, release

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--pool', required=True, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    if shutil.disk_usage(args.output.parent).free < 10 * 1024**3:
        raise RuntimeError('Less than 10 GiB free')
    args.output.mkdir(exist_ok=False)
    acquire(directory=str(args.pool))
    try:
        import bpy
        import numpy as np
        from mathutils import Vector
        rows = []
        for label, relative, frame, anchor in [
            ('initial60', 'shared-wheel-approach-v1/candidate.blend', 61, [0, 0, 0]),
            ('join65', 'combined-early-breakup-v1/candidate.blend', 66, [0, 0, 0]),
            ('terminal99', 'box-texture-bake-v8/candidate-ready.blend', 1, [1330, -471.828857421875, 53.850616455078125]),
        ]:
            source = args.input / relative
            bpy.ops.wm.open_mainfile(filepath=str(source))
            bpy.context.scene.frame_set(frame)
            bpy.context.view_layer.update()
            arrays = {}
            objects = []
            for obj in bpy.context.scene.objects:
                if obj.type != 'MESH':
                    continue
                if any(s in obj.name.lower() for s in ['wheel', 'axle', 'bearing', 'harness']):
                    continue
                if obj.name == 'Detached finite box':
                    continue
                key = f'object{len(objects)}'
                obj.data.calc_loop_triangles()
                vertices = np.array([list(v.co) for v in obj.data.vertices], dtype=np.float64)
                matrix = np.array(obj.matrix_world, dtype=np.float64)
                world = np.column_stack((vertices, np.ones(len(vertices)))) @ matrix.T
                world = world[:, :3] + np.array(anchor)
                tris = np.array([list(t.vertices) for t in obj.data.loop_triangles], dtype=np.int32)
                arrays[key + '_world'] = world
                arrays[key + '_triangles'] = tris
                arrays[key + '_local'] = vertices
                objects.append({'key': key, 'name': obj.name, 'vertices': len(vertices), 'triangles': len(tris), 'matrix_world': matrix.tolist(), 'anchor': anchor, 'materials': [m.name if m else None for m in obj.data.materials], 'mesh_identity_sha256': hashlib.sha256(vertices.tobytes() + tris.tobytes()).hexdigest()})
            np.savez_compressed(args.output / (label + '.npz'), **arrays)
            rows.append({'state': label, 'source': str(source), 'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(), 'frame': frame, 'objects': objects})
        (args.output / 'surfaces.json').write_text(json.dumps({'scope': 'body and deck only; wheels, axles, bearings, harness and box excluded', 'states': rows}, indent=2) + '\n')
    finally:
        release()

if __name__ == '__main__':
    main()
