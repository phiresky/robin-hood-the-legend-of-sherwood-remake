"""Read every triangle of a GLB as world-space float32 corner positions (CPU, no bpy).

compare(a, b) -> dict: identical multiset of triangles (winding kept; each triangle rotated so its
lexicographically smallest corner comes first), node matrices, primitive counts.
"""
import json, struct
from pathlib import Path
import numpy as np

COMP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NCOMP = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def _load(path):
    data = Path(path).read_bytes()
    assert data[:4] == b'glTF'
    n, kind = struct.unpack_from('<II', data, 12); assert kind == 0x4E4F534A
    doc = json.loads(data[20:20 + n])
    off = 20 + n; m, kind2 = struct.unpack_from('<II', data, off); assert kind2 == 0x004E4942
    return doc, data[off + 8:off + 8 + m]


def _accessor(doc, binary, i):
    a = doc['accessors'][i]; bv = doc['bufferViews'][a['bufferView']]
    dt = np.dtype(COMP[a['componentType']]); k = NCOMP[a['type']]
    start = bv.get('byteOffset', 0) + a.get('byteOffset', 0); stride = bv.get('byteStride', dt.itemsize * k)
    assert 'sparse' not in a
    if stride == dt.itemsize * k:
        return np.frombuffer(binary, dt, a['count'] * k, start).reshape(a['count'], k)
    rows = [np.frombuffer(binary, dt, k, start + r * stride) for r in range(a['count'])]
    return np.array(rows)


def _local(node):
    if 'matrix' in node:
        return np.array(node['matrix'], np.float64).reshape(4, 4).T
    t = np.array(node.get('translation', [0, 0, 0]), np.float64); r = node.get('rotation', [0, 0, 0, 1]); s = np.array(node.get('scale', [1, 1, 1]), np.float64)
    x, y, z, w = r
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4); M[:3, :3] = R * s; M[:3, 3] = t
    return M


def triangles(path):
    doc, binary = _load(path)
    parents = {c: i for i, n in enumerate(doc['nodes']) for c in n.get('children', [])}
    out, mats, prims = [], [], 0
    for i, node in enumerate(doc['nodes']):
        if 'mesh' not in node:
            continue
        M = _local(node); j = i
        while j in parents:
            j = parents[j]; M = _local(doc['nodes'][j]) @ M
        mats.append(M.round(9).tolist())
        for p in doc['meshes'][node['mesh']]['primitives']:
            assert p.get('mode', 4) == 4
            pos = _accessor(doc, binary, p['attributes']['POSITION']).astype(np.float64)
            idx = _accessor(doc, binary, p['indices']).reshape(-1, 3).astype(np.int64) if 'indices' in p else np.arange(len(pos)).reshape(-1, 3)
            w = (pos @ M[:3, :3].T + M[:3, 3]).astype(np.float32)
            out.append(w[idx]); prims += 1
    T = np.concatenate(out)  # (n, 3 corners, 3)
    # canonical cyclic rotation: smallest corner first, winding preserved
    first = np.zeros(len(T), np.int64)
    for c in (1, 2):
        a, b = T[:, c], T[np.arange(len(T)), first]
        less = (a[:, 0] < b[:, 0]) | ((a[:, 0] == b[:, 0]) & ((a[:, 1] < b[:, 1]) | ((a[:, 1] == b[:, 1]) & (a[:, 2] < b[:, 2]))))
        first = np.where(less, c, first)
    rot = np.stack([(first + k) % 3 for k in range(3)], 1)
    C = T[np.arange(len(T))[:, None], rot].reshape(len(T), 9)
    C = C[np.lexsort(C.T[::-1])]
    return C, mats, prims, doc


def compare(a, b):
    A, ma, pa, _ = triangles(a); B, mb, pb, _ = triangles(b)
    same = A.shape == B.shape and bool(np.array_equal(A.view(np.uint32), B.view(np.uint32)))
    return dict(triangles_a=len(A), triangles_b=len(B), triangle_positions_bitwise_identical=same, node_world_matrices_equal=ma == mb,
                primitives_a=pa, primitives_b=pb)


if __name__ == '__main__':
    import sys
    print(json.dumps(compare(sys.argv[1], sys.argv[2])))
