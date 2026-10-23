"""Minimal read-only glTF-binary reader (numpy) for audits; no external deps."""
import json, struct
import numpy as np

CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def load(path):
    b = open(path, 'rb').read()
    magic, ver, total = struct.unpack_from('<III', b, 0)
    assert magic == 0x46546C67
    jl, jt = struct.unpack_from('<II', b, 12)
    doc = json.loads(b[20:20 + jl])
    off = 20 + jl
    binc = b''
    if off < len(b):
        bl, bt = struct.unpack_from('<II', b, off)
        binc = b[off + 8: off + 8 + bl]
    if len(doc.get('buffers', [])) > 1:  # extra buffers by uri (relative to the GLB); buffer 0 is the BIN chunk
        import os, base64
        bufs = []
        for i, bf in enumerate(doc['buffers']):
            if 'uri' not in bf:
                bufs.append(binc)
            elif bf['uri'].startswith('data:'):
                bufs.append(base64.b64decode(bf['uri'].split(',', 1)[1]))
            else:
                bufs.append(open(os.path.join(os.path.dirname(str(path)), bf['uri']), 'rb').read())
        return doc, bufs
    return doc, binc


def _buf(binc, bv):
    return binc[bv.get('buffer', 0)] if isinstance(binc, list) else binc


def accessor(doc, binc, i):
    a = doc['accessors'][i]
    bv = doc['bufferViews'][a['bufferView']]
    binc = _buf(binc, bv)
    dt = np.dtype(CT[a['componentType']])
    n = NC[a['type']]
    start = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    stride = bv.get('byteStride', 0) or dt.itemsize * n
    raw = np.frombuffer(binc, dtype=np.uint8, count=stride * (a['count'] - 1) + dt.itemsize * n, offset=start)
    out = np.lib.stride_tricks.as_strided(raw, shape=(a['count'], dt.itemsize * n), strides=(stride, 1)).copy()
    return out.view(dt).reshape(a['count'], n) if n > 1 else out.view(dt).reshape(a['count'])


def node_matrices(doc):
    def local(n):
        if 'matrix' in n:
            return np.array(n['matrix'], float).reshape(4, 4).T
        t = np.array(n.get('translation', [0, 0, 0]), float)
        r = n.get('rotation', [0, 0, 0, 1]); s = np.array(n.get('scale', [1, 1, 1]), float)
        x, y, z, w = r
        R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        M = np.eye(4); M[:3, :3] = R * s; M[:3, 3] = t
        return M
    world = {}
    parent = {}
    for i, n in enumerate(doc['nodes']):
        for c in n.get('children', []):
            parent[c] = i
    def get(i):
        if i in world:
            return world[i]
        m = local(doc['nodes'][i])
        if i in parent:
            m = get(parent[i]) @ m
        world[i] = m
        return m
    for i in range(len(doc['nodes'])):
        get(i)
    return world


def triangles(doc, binc, scene=None):
    """Yield (node_index, prim_index, material, world_xyz[n,3,3]) for TRIANGLES primitives."""
    world = node_matrices(doc)
    nodes = range(len(doc['nodes']))
    if scene is not None:
        keep = set()
        def walk(i):
            keep.add(i)
            for c in doc['nodes'][i].get('children', []):
                walk(c)
        for r in doc['scenes'][scene]['nodes']:
            walk(r)
        nodes = sorted(keep)
    for ni in nodes:
        n = doc['nodes'][ni]
        if 'mesh' not in n:
            continue
        M = world[ni]
        for pi, p in enumerate(doc['meshes'][n['mesh']]['primitives']):
            if p.get('mode', 4) != 4:
                continue
            pos = accessor(doc, binc, p['attributes']['POSITION']).astype(float)
            pos = pos @ M[:3, :3].T + M[:3, 3]
            idx = accessor(doc, binc, p['indices']).astype(np.int64) if 'indices' in p else np.arange(len(pos))
            yield ni, pi, p.get('material'), pos[idx.reshape(-1, 3)]


def view_bytes(doc, binc, bv_index):
    bv = doc['bufferViews'][bv_index]
    o = bv.get('byteOffset', 0)
    return _buf(binc, bv)[o:o + bv['byteLength']]


def write(path, doc, binc, replace=None):
    """Write a GLB; `replace` maps bufferView index -> new bytes. All other views are copied verbatim."""
    replace = replace or {}
    doc = json.loads(json.dumps(doc))
    out = bytearray()
    for i, bv in enumerate(doc['bufferViews']):
        data = replace.get(i, view_bytes(doc, binc, i))
        while len(out) % 4:
            out.append(0)
        bv['byteOffset'] = len(out)
        bv['byteLength'] = len(data)
        out += data
    while len(out) % 4:
        out.append(0)
    doc['buffers'] = [dict(byteLength=len(out))]
    js = json.dumps(doc, separators=(',', ':')).encode()
    js += b' ' * ((-len(js)) % 4)
    blob = struct.pack('<III', 0x46546C67, 2, 28 + len(js) + len(out)) + struct.pack('<II', len(js), 0x4E4F534A) + js + struct.pack('<II', len(out), 0x004E4942) + bytes(out)
    open(path, 'wb').write(blob)
    return blob
