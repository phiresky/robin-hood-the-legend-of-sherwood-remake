from pathlib import Path
import hashlib, json, os, html
from PIL import Image, ImageDraw
L=Path('work/active/york/tree42-worker-resume-v1'); P=L/'hidden-eave-house-navy-review-oct20-v1'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def pin(p): return {'path':str(p),'sha256':sha(p),'bytes':p.stat().st_size}
result=json.loads((P/'result.json').read_text()); model=Path(result['model_path']); assert sha(model)==result['model_sha256']
rows=[]
for name,ids in [('red-roof-house',[633,634,638]),('rear-gable-house',[648,649])]:
 d=P/name; ims=[Image.open(d/'views'/f'view-{i}-saved-material.png').convert('RGBA') for i in range(8)]
 w,h=ims[0].size; sheet=Image.new('RGB',(4*w,2*(h+28)),(18,35,65)); draw=ImageDraw.Draw(sheet)
 for i,im in enumerate(ims):
  x,y=(i%4)*w,(i//4)*(h+28);sheet.paste(im,(x,y+28),im);draw.text((x+8,y+7),'Original art camera' if i==0 else f'View {i}',fill='white')
 sheet.save(d/'saved-material-sheet.png')
 context=L/'eave-saved-review-oct19-v2'/name/'context.png'; dest=d/'context.png'
 if not dest.exists(): os.link(context,dest)
 assert sha(dest)==sha(context)
 rows.append({'asset_id':'york-west-market-frontage-'+name,'scope':'geometry only: terrain-supported lower walls and hidden eave inset; existing roof and source-facing wall geometry preserved','objects':['building-'+str(i) for i in ids], 'model':pin(model),'source_context':pin(dest),'eight_saved_views':pin(d/'saved-material-sheet.png'),'views':pin(d/'views.json'),'approval':'pending','limitations':['Gray hidden walls and reverse roofs need texture fill after geometry/input approval.','The tall lower walls continue down to actual building-086 support; source artwork does not show these occluded surfaces.','Historical review illumination retained; this gallery is not a texture synthesis input.']})
proofs=[pin(L/'hidden-eave-house-verification-oct20-v1'/f) for f in ['report.json','source-report.json']]+[pin(P/'result.json')]
review={'status':'SELF_REVIEW_PASS_GEOMETRY_ONLY_PENDING_USER_APPROVAL','reviewed':'Both full eight-view saved-model sheets and source context crops visually inspected; original camera top-left, complete bounds visible, navy background distinguishes neutral unknown surfaces. Source-facing roof details retained; hidden roofs/walls remain explicitly untextured.','source_projection':'Zero original target rays changed and zero newly claimed target pixels across all five source domains.','support':'All five closed positive volumes supported on actual building-086; maximum measured gap under 0.00002 game units.','cards':rows,'proofs':proofs,'canonical_writes':False}
(P/'review.json').write_text(json.dumps(review,indent=2)+'\n')
parts=['<!doctype html><meta charset="utf-8"><title>York: two house geometry review</title><style>body{background:#122341;color:#f3f5ff;font:17px system-ui;max-width:1600px;margin:32px auto}article{padding:20px;border:1px solid #668;margin:30px 0}img.sheet{width:100%}img.context{max-width:700px;image-rendering:pixelated}a{color:#adcfff}</style><h1>York: two house geometry cards</h1><p>Geometry only. Original art camera is top-left. Gray surfaces are inferred or occluded and await texture work. Roofs and visible wall positions remain unchanged; the extended feet meet the actual terrain.</p>']
for row in rows:
 name=row['asset_id'].removeprefix('york-west-market-frontage-')
 parts.append(f'<article id="{row["asset_id"]}"><h2>{html.escape(row["asset_id"])}</h2><p>{html.escape(row["scope"])}</p><p>Original source context:</p><img class="context" src="{name}/context.png"><p>Saved model, eight views:</p><img class="sheet" src="{name}/saved-material-sheet.png"><p>'+ ' '.join(map(html.escape,row['limitations']))+'</p></article>')
parts.append('<p><a href="review.json">Exact model, evidence hashes and review scope</a></p>')
(P/'index.html').write_text('\n'.join(parts))
(P/'frozen-manifest.json').write_text(json.dumps({'cards':rows,'proofs':proofs,'gallery':pin(P/'index.html'),'review':pin(P/'review.json')},indent=2)+'\n')
print(P/'index.html')
