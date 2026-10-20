"""Freeze hashes and an eight-view gallery for the saved static log fill."""
from pathlib import Path
import json,hashlib,html
R=Path.cwd();D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';O=D/'approved-v46-texture-baked-oct20-v2'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert (O/'verification.json').is_file()
images=[O/'actual'/f'view-{i}-textured.png' for i in range(8)]
assert all(p.is_file() for p in images)
r=json.loads((O/'report.json').read_text())
files=[O/'model.blend',O/'report.json',O/'verification.json',*images]
card={'id':'croisement02-log-trap-v46-static-appearance','status':'ROOT_REVIEW_REQUIRED','scope':'Static ready pile appearance only; 18 approved solids unchanged. Transition and fallen endpoint excluded.','model_sha256':sha(O/'model.blend'),'protected_atlas_texels':r['counts']['protected_texels_including_padding'],'generated_atlas_texels':r['counts']['generated_texels_including_padding'],'unfilled_atlas_texels':r['counts']['unfilled_texels_including_padding'],'limitations':['Unfilled count includes hidden and atlas padding; this is eight-view static appearance review, not full animated exposure coverage.'],'pins':[{'path':str(p.relative_to(R)),'sha256':sha(p)} for p in files]}
(O/'card.json').write_text(json.dumps(card,indent=2)+'\n')
(O/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Log pile static texture</title><style>body{background:#102235;color:#eee;font:16px sans-serif}main{display:grid;grid-template-columns:repeat(4,1fr)}img{width:100%;background:#194b78}</style><h1>Log pile static appearance</h1><p>Original art camera top-left. Exact approved 18-piece geometry; unknown wood texture filled. Motion and fallen endpoint excluded.</p><main>'+''.join('<img src="actual/'+p.name+'?sha='+sha(p)+'">' for p in images)+'</main>')
print(json.dumps(card,indent=2))
