"""Explicit alpha-positive contact samples across all fourteen authored poses."""
from pathlib import Path
import io, json
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load, arr, sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / 'level-editor/work/active/croisement02/profile01-current-input-v1'
OUT = BASE / 'contact-candidate-v5/temporal-v1/attachment-samples.json'
plan = json.loads((BASE/'contact-physical-plan-v1/source-and-depth-plan.json').read_text())
angle = np.deg2rad(35)
barycentrics = np.array([[1/3]*3, [.5,.5,0], [.5,0,.5], [0,.5,.5]])
rows = []

def rgba_at(image, uv):
    xy = np.floor(uv * [image.shape[1], image.shape[0]]).astype(int)
    xy = np.clip(xy, [0,0], [image.shape[1]-1,image.shape[0]-1])
    return image[xy[1],xy[0]]

for phase in range(14):
    path = BASE/f'contact-candidate-v5/temporal-v1/frame-{phase:02}.glb'
    doc, binary = load(path)
    def image(material):
        return np.array(Image.open(io.BytesIO(image_bytes(doc,binary,material))).convert('RGBA'))
    retained = []
    for node_id in [0,1,2]:
        node = doc['nodes'][node_id]
        for primitive_id, primitive in enumerate(doc['meshes'][node['mesh']]['primitives']):
            v = arr(doc,binary,primitive['attributes']['POSITION']).copy()
            if phase and primitive.get('targets'):
                v += arr(doc,binary,primitive['targets'][phase-1]['POSITION'])
            world = (np.c_[v,np.ones(len(v))]@matrix(node).T)[:,:3]
            q = np.c_[world[:,0],world[:,2]*np.sin(angle)-world[:,1]*np.cos(angle),world[:,1]*np.sin(angle)+world[:,2]*np.cos(angle)]
            indices = arr(doc,binary,primitive['indices']).reshape(-1,3)
            retained.append((node_id,primitive_id,primitive,q[indices],arr(doc,binary,primitive['attributes']['TEXCOORD_0'])[indices],image(primitive['material'])))
    for group_id, group in enumerate(['left','right']):
        center_delta = np.array(plan['groups'][group_id]['observations'][phase]['centroid'])-np.array(plan['groups'][group_id]['observations'][0]['centroid'])
        for role_id, role in enumerate(['owner','receiver']):
            node_id = 3+2*group_id+role_id
            primitive = doc['meshes'][doc['nodes'][node_id]['mesh']]['primitives'][0]
            body_image = image(primitive['material'])
            body = np.load(BASE/f'contact-prototype-v2/{group}-{role}/solid-mesh.npz')
            vertices = body['art_depth_vertices'].copy()
            if role == 'owner':
                vertices[:,:2] += center_delta
            triangles = vertices[body['triangles']]
            normals = np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0])
            normals /= np.linalg.norm(normals,axis=1)[:,None]
            hits = []
            for ni,pi,p,t,uv,texture in retained:
                candidate = (t.max(1)>=vertices.min(0)).all(1)&(t.min(1)<=vertices.max(0)).all(1)
                for triangle_id in np.flatnonzero(candidate):
                    for bary in barycentrics:
                        point = bary@t[triangle_id]
                        if np.max(np.einsum('ij,ij->i',normals,point-triangles[:,0]))>1e-7:
                            continue
                        if rgba_at(texture,bary@uv[triangle_id])[3]<128 or rgba_at(body_image,point[:2]/[1792,1152])[3]<128:
                            continue
                        hits.append(dict(node=ni,primitive=pi,triangle=int(triangle_id),material=doc['materials'][p['material']]['name'],point=point.tolist()))
            rows.append(dict(phase=phase,group=group,role=role,model_sha256=sha(path),positive_samples=len(hits),samples=hits[:3]))
    print(phase,[r['positive_samples']for r in rows[-4:]],flush=True)
OUT.write_text(json.dumps(dict(status='TEMPORAL_OPAQUE_CONTACT_SAMPLES_NOT_COMPLETE_GAP_PROOF',rows=rows,limits=['Both retained and reconstructed material alpha checked at each positive sample.','No positive samples does not prove separation; these are finite centroid/midpoint samples.','Retained inferred crown material is not independently observed wood.','Separate nodes may intersect; no welded-topology claim.']),indent=2)+'\n')
