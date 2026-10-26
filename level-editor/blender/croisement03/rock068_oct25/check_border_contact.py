"""Check proposed foliage first hits with frozen rock, shrubs, wood and terrain."""
from pathlib import Path
import hashlib
import json
import sys
import numpy as np
from PIL import Image

WT=Path(__file__).resolve().parents[4]
B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1'
D=B/'rock068-repair-oct25-v1'
O=B/'border-crowns50-53-63-oct26-v1'
sys.path.insert(0,str(WT/'level-editor/refinement'))
from render_slots import acquire,release


def main():
    candidate=O/(sys.argv[1] if len(sys.argv)>1 else 'volume-candidate-v5');out=candidate/'context-check-v1';out.mkdir(exist_ok=False)
    acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
    try:
        sys.path.insert(0,str(B/'rocks-completion-oct24-v1/tools'))
        import scene_render as sr
        scene=json.loads((B/'canonical-snapshot-oct25-v2/croisement03.rhlos-map.json').read_text())
        paths={
            'croisement03-group-068':D/'rock069-plane-v26/model.glb',
            'croisement03-group-078':D/'canonical-context/3d-assets/croisement03/croisement03-group-078/model.glb',
            'croisement03-group-037':O/'canonical-context/3d-assets/croisement03/croisement03-group-037/model.glb',
            'croisement03-group-082':O/'canonical-context/3d-assets/croisement03/croisement03-group-082/model.glb'}
        items=[]
        for aid,path in paths.items():
            t=next(p['transform'] for p in scene['placements'] if aid in p['assets'])
            items.append((aid,path,np.array([t['dx'],t['dz']/sr.C,t['dy']/sr.S])))
        ground=scene['sceneAssets'][0]
        items.append((ground['id'],D/'root-terrain-context-oct25-v1'/ground['model'],np.zeros(3)))
        sr.scene_items=lambda:items
        before,_,_,_=sr.render_scene([120,760,450,200])
        crowns=[(f'border-mask{mid}',candidate/f'border-mask{mid}.glb',np.zeros(3)) for mid in (50,53,63)]
        sr.scene_items=lambda:items+crowns
        after,owner,_,ids=sr.render_scene([120,760,450,200])
        expected=np.array(Image.open(O/'source-proposal-v1/union-source.png'));mask=expected[...,3]>0
        changed=np.any(before!=after,axis=2)
        report={'status':'SCOPED_NATIVE_CONTEXT_CHECK','models':{str(path):hashlib.sha256(path.read_bytes()).hexdigest() for _,path,_ in items+crowns},
            'outside_crown_union_changed_pixels':int((changed&~mask).sum()),
            'crown_union_rgb_mismatches':int((mask&np.any(after[...,:3]!=expected[...,:3],axis=2)).sum()),
            'visible_owner_counts':{name:int(((owner==i)&mask).sum()) for i,name in enumerate(ids)},
            'scope':'Current frozen037/078/082, terrain, proposed rockv26 and all three proposed crowns. Original camera only; this does not certify full scene or crown depth/ground anchoring.'}
        Image.fromarray(before).save(out/'before.png');Image.fromarray(after).save(out/'after.png')
        (out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
    finally:release()


if __name__=='__main__':main()
