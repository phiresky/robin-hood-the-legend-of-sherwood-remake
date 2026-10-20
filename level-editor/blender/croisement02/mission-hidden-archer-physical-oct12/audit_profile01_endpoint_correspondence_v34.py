"""Identify physical endpoint correspondence without changing any endpoint."""
from pathlib import Path
import hashlib,json
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
ROOT=Path(__file__).resolve().parents[4]
B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1'
OUT=B/'endpoint-correspondence-v34';OUT.mkdir(exist_ok=False)
phases=['initial','transition-0','transition-1','applied'];rows=[];meshes=[]
for phase in phases:
 p=B/('grazing-wood-lobes-v25' if phase=='initial' else 'remaining-state-geometry-v32/'+phase)
 model=B/'initial-saved-model-v27/model.glb' if phase=='initial' else p/'saved/model.glb'
 data=np.load(p/'art-depth-mesh.npz');v=data['vertices'];f=data['triangles']
 n,labels=connected_components(coo_matrix((np.ones(f.size),(f.ravel(),f[:,[1,2,0]].ravel())),shape=(len(v),len(v))),directed=False)
 components=[]
 for label in range(n):
  ids=np.flatnonzero(labels==label);tri=f[np.all(labels[f]==label,axis=1)]-ids[0]
  components.append(dict(label=label,first_vertex=int(ids[0]),vertices=len(ids),triangles=len(tri),topology_sha256=hashlib.sha256(tri.astype('<i8').tobytes()).hexdigest()))
 contact=json.loads((p/'alpha-contact-audit.json').read_text());assert contact['all_lobes_have_opaque_axis_crossing']
 spec=json.loads((p/'support-spec.json').read_text());controls=spec['controls']
 rows.append(dict(phase=phase,model=str(model),model_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),components=components,controls=[c['name'] for c in controls],anchor=controls[0]['start']))
 meshes.append((v,f,labels))
foliage=[]
for i in range(24):
 signatures=[r['components'][i]['topology_sha256'] for r in rows];assert len(set(signatures))==1
 foliage.append(dict(component=i,lobe=i//3,role=['closed-envelope','transverse-0','transverse-1'][i%3],topology_sha256=signatures[0],vertex_counts=[r['components'][i]['vertices'] for r in rows]))
assert all(np.array_equal(r['anchor'],rows[0]['anchor']) for r in rows)
source=json.loads((B/'four-reference-state-inputs-v26/inputs.json').read_text())
transition=[r for r in source['rows'] if r['phase']!='initial'];timeline=[];tick=0
for r in transition:
 duration=r['frame']['delay']+1;assert duration==r['frame']['duration'];timeline.append(dict(start_tick=tick,end_tick_exclusive=tick+duration,phase=r['phase'],source_index=r['frame']['index'],sound_id=r['frame']['sound_id']));tick+=duration
report=dict(status='EXACT_ENDPOINT_CORRESPONDENCE_PREPARATION',endpoints=rows,foliage_components=foliage,anchor_identical=True,transition_timeline=timeline,transition_duration_ticks=tick,final_phase='applied',sampling='Discrete source endpoints: hold frame over its tick interval; applied endpoint persists afterward. No interpolation inferred from matching topology.',support_correspondence='Eight retained support segments share identity in all four poses. Initial has two inferred upper twigs; transition poses have three, with different lobe attachments in applied. Additional twigs must not be matched by raw vertex index.',limits=['No new geometry, textures, approval or publication.','Same topology does not establish safe interpolation; no interpolated motion generated.','Runtime reset, phase selection, source occlusion and reveal composition remain to be qualified.'])
(OUT/'report.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(dict(foliage_components=len(foliage),anchor_identical=True,transition_timeline=timeline,support_counts=[len(r['controls']) for r in rows])))
