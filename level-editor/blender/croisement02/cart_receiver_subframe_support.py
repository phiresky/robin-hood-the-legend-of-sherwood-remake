"""Densify only receiver translation to follow rigid support between native keys."""
import hashlib
import json
import struct
import numpy as np
from scipy.spatial.transform import Rotation, Slerp
from scipy.spatial import ConvexHull
from cart_motion_glb_survey import OUT, LIB, load, SIN, COS
from PIL import Image


def main():
    source = OUT / 'south-cart/receiver-roll-hypothesis-v1'
    manifest = json.loads((source / 'manifest.json').read_text())
    raw = (source / 'candidate.glb').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == manifest['model_sha256']
    length = struct.unpack_from('<I', raw, 12)[0]
    doc = json.loads(raw[20:20 + length])
    binary = bytearray(raw[28 + length:])
    original_binary = bytes(binary)
    scope = json.loads((OUT / 'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    objects = load(scope['family']['physical']['applied'][0])
    vertices = np.concatenate([v for name, v, _ in objects if name in manifest['parts']])
    pivot = np.array(manifest['pivot'])
    relative = vertices - pivot
    # A linear support minimum is attained at a convex-hull vertex.
    support_vertices = relative[ConvexHull(relative).vertices]
    keys = manifest['keys']
    ticks = np.array([k['local_tick'] for k in keys], dtype=float)
    positions = np.array([k['translation'] for k in keys])
    rotations = Rotation.from_quat([k['rotation'] for k in keys])
    slerp = Slerp(ticks, rotations)
    support = float(vertices[:, 1].min())
    subdivisions = 64
    dense_ticks = np.unique(np.concatenate([np.linspace(a, b, subdivisions + 1) for a, b in zip(ticks[:-1], ticks[1:])]))
    translations = []
    shifts = []
    for tick in dense_ticks:
        position = np.array([np.interp(tick, ticks, positions[:, i]) for i in range(3)])
        moved = slerp([tick]).apply(support_vertices)[..., 1] + position[1]
        delta = support - float(moved.min())
        # Shift along the native camera ray: all source screen coordinates stay fixed.
        position += np.array([0, delta, delta * COS / SIN])
        if tick in ticks:
            assert abs(delta) < .0001
            position = positions[np.flatnonzero(ticks == tick)[0]].copy()
        translations.append(position)
        shifts.append(delta)
    def accessor(data, kind):
        while len(binary) % 4:
            binary.append(0)
        values = np.array(data, dtype='<f4')
        view = len(doc['bufferViews'])
        doc['bufferViews'].append(dict(buffer=0, byteOffset=len(binary), byteLength=values.nbytes))
        binary.extend(values.tobytes())
        index = len(doc['accessors'])
        acc = dict(bufferView=view, componentType=5126, count=len(values), type=kind)
        if kind == 'SCALAR':
            acc.update(min=[float(values.min())], max=[float(values.max())])
        doc['accessors'].append(acc)
        return index
    animation = doc['animations'][0]
    channel = next(c for c in animation['channels'] if c['target']['path'] == 'translation')
    sampler = animation['samplers'][channel['sampler']]
    sampler['input'] = accessor(dense_ticks / 25, 'SCALAR')
    sampler['output'] = accessor(translations, 'VEC3')
    doc['buffers'][0]['byteLength'] = len(binary)
    encoded = json.dumps(doc, separators=(',', ':')).encode()
    encoded += b' ' * (-len(encoded) % 4)
    binary += b'\0' * (-len(binary) % 4)
    result = struct.pack('<III', 0x46546c67, 2, 28 + len(encoded) + len(binary)) + struct.pack('<II', len(encoded), 0x4e4f534a) + encoded + struct.pack('<II', len(binary), 0x004e4942) + binary
    assert bytes(binary[:len(original_binary)]) == original_binary
    dest = OUT / 'south-cart/receiver-subframe-support-v3'
    dest.mkdir(exist_ok=False)
    (dest / 'candidate.glb').write_bytes(result)
    # Independently read the saved float32 accessors, including actual time rounding.
    saved = (dest / 'candidate.glb').read_bytes()
    n = struct.unpack_from('<I', saved, 12)[0]
    saved_doc = json.loads(saved[20:20+n]); saved_bin = saved[28+n:]
    def read(i, width):
        acc = saved_doc['accessors'][i]; view = saved_doc['bufferViews'][acc['bufferView']]
        return np.frombuffer(saved_bin, '<f4', acc['count'] * width, view['byteOffset']).reshape(-1, width).astype(float)
    tr = saved_doc['animations'][0]['samplers'][channel['sampler']]
    st = read(tr['input'], 1)[:, 0] * 25
    sp = read(tr['output'], 3)
    rchannel = next(c for c in saved_doc['animations'][0]['channels'] if c['target']['path'] == 'rotation')
    rs = saved_doc['animations'][0]['samplers'][rchannel['sampler']]
    rt = read(rs['input'], 1)[:, 0] * 25
    rq = read(rs['output'], 4)
    saved_slerp = Slerp(rt, Rotation.from_quat(rq))
    minimum = 1e9; maximum = -1e9; samples = 0
    for a, b in zip(st[:-1], st[1:]):
        for tick in np.linspace(a, b, 5):
            tick = float(np.clip(tick, rt[0], rt[-1]))
            p = np.array([np.interp(tick, st, sp[:, i]) for i in range(3)])
            y = float((saved_slerp([tick]).apply(support_vertices)[:, 1] + p[1]).min())
            minimum = min(minimum, y); maximum = max(maximum, y); samples += 1
    assert minimum >= support - .001 and maximum <= support + .005, (minimum, maximum)
    screen_error = max(abs((p[2]-np.interp(t, ticks, positions[:,2]))*SIN-(p[1]-np.interp(t,ticks,positions[:,1]))*COS) for t,p in zip(dense_ticks,translations))
    assert screen_error < 1e-9
    report = dict(status='PASS saved subframe sampled support; private geometry hypothesis remains unapproved', model_sha256=hashlib.sha256(saved).hexdigest(), parent_sha256=manifest['model_sha256'], support_y=support, samples=samples, minimum_y=minimum, maximum_y=maximum, translation_keys=len(translations), rotation_keys=len(keys), native_key_poses_unchanged=True, original_binary_unchanged=True, source_projection_error=screen_error, maximum_camera_ray_y_shift=float(max(abs(np.array(shifts)))), limitations=['Sampled contact against the existing flat support assumption, not a continuous terrain certificate.', 'Source fidelity, body-body contact, phase RGB and wheel spin remain unresolved.'])
    (dest / 'subframe-ground-audit.json').write_text(json.dumps(report, indent=2)+'\n')
    manifest.update(model_sha256=report['model_sha256'], parent_model_sha256=report['parent_sha256'], support_refinement=report)
    (dest / 'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
    contract = json.loads((LIB / scope['contract']['path']).read_text())
    terminal_source = Image.new('RGBA', (1792, 1152))
    source_rows = []
    for owner in contract['native']['elements']:
        if owner['id'] not in scope['family']['element_ids']:
            continue
        frame = owner['frames'][-1]
        source_path = LIB / frame['path']
        assert hashlib.sha256(source_path.read_bytes()).hexdigest() == frame['sha256']
        position = [a + b for a, b in zip(owner['display_position'], frame['offset'])]
        terminal_source.alpha_composite(Image.open(source_path).convert('RGBA'), position)
        source_rows.append(dict(id=owner['id'], frame=len(owner['frames'])-1,
                                path=frame['path'], sha256=frame['sha256'], position=position))
    terminal_source.crop((980,710,1230,980)).resize((750,810), Image.Resampling.NEAREST).save(dest / 'all-terminal-owner-source.png')
    (dest / 'terminal-owner-source.json').write_text(json.dumps(source_rows, indent=2)+'\n')
    print(json.dumps(report, indent=2))

if __name__ == '__main__':
    main()
