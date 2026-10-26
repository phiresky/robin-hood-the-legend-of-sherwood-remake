"""Package saved border-crown views and exact source/context evidence for scoped review."""
from pathlib import Path
import hashlib
import html
import json
import shutil
import sys
from PIL import Image,ImageDraw

WT=Path(__file__).resolve().parents[4]
B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1'
O=B/'border-crowns50-53-63-oct26-v1'
V=O/(sys.argv[1] if len(sys.argv)>1 else 'volume-candidate-v7')


def main():
    gallery=V/'geometry-review-v1';gallery.mkdir(exist_ok=False)
    pins={}
    def copy(path,name):
        pins[str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
        shutil.copyfile(path,gallery/name)
    copy(B/'rock068-repair-oct25-v1/root-mask50-full-context-v1/original-context.png','original-context.png')
    copy(V/'context-check-v1/after.png','proposed-context.png')
    sections=[]
    for mid in (50,53,63):
        for mode in ('solid','textured'):
            sheet=Image.new('RGB',(1280,680),'#173442');draw=ImageDraw.Draw(sheet)
            for i in range(8):
                p=V/f'full-mask{mid}-v1/{mode}-v{i}.png'
                copy(p,f'{mid}-{mode}-{i}.png')
                im=Image.open(p).convert('RGBA');im.thumbnail((320,310))
                x=(i%4)*320+(320-im.width)//2;y=(i//4)*340+25
                sheet.paste(im,(x,y),im)
                draw.text(((i%4)*320+8,(i//4)*340+5),f'{mid} {mode} {i}'+(' ORIGINAL CAMERA' if i==0 else ''),fill='white')
            sheet.save(gallery/f'{mid}-{mode}-eight.png')
        sections.append(f'<h2>Border crown — mask {mid}</h2><p>Observed source-facing leaf colors are retained. Gray foliage, depth, hidden continuation and off-map volume are inferred. No trunk or measured ground contact is claimed.</p><img src="{mid}-solid-eight.png"><img src="{mid}-textured-eight.png">')
        copy(V/f'border-mask{mid}.glb',f'border-mask{mid}.glb')
    for p in [V/'native-check.json',V/'context-check-v1/report.json',O/'source-proposal-v1/report.json',O/'nearby-coverage-v1/report.json']:
        pins[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
    page='''<!doctype html><meta charset="utf-8"><title>C3 border crown geometry proposal</title>
<style>body{background:#102731;color:#eee;font:16px system-ui;max-width:1320px;margin:30px auto}img{max-width:100%;margin:8px 0}p{max-width:1000px}.context img{width:48%;image-rendering:pixelated}</style>
<h1>C3 border crown geometry proposal — masks50/53/63</h1>
<p>Private geometry proposal. No geometry approval, texture synthesis or publication is claimed. Original camera is top-left in every sheet. The whole crown is shown beyond the map boundary.</p>
<p>The previous rock/flat receiver contains these foreground leaves. New crowns preserve all35,419 native pixels, with zero added pixels or RGB changes. With frozen rock/shrub/wood/terrain context, all crown pixels hit the proposed crown owners and zero pixels outside their union change. These checks cover the stated local context, not the complete map or all animated states.</p>
<p>Overlap ordering of7,012 pixels is inferred from crown silhouettes:53 and63 lie before50. Hidden50 foliage continues behind them. Original masking behavior does not establish physical tree depth. All existing rock and terrain bytes remain unchanged pending joint receiver-domain review.</p>
<p>Only the two permitted Leicester trees inform construction. Their shallow depth is not copied. Crowns use a smooth source-facing patch surface and nine layers of small varied foliage patches; they remain coarse inferred envelopes. Gray rear/off-map areas need later appearance work with supplementary references. There is no observed trunk.</p>
<div class="context"><img src="original-context.png" title="Original artwork"><img src="proposed-context.png" title="Proposed local context"></div>'''+''.join(sections)
    if V.name.startswith(('patch-front','scattered-depth')):
        page=page.replace('a smooth source-facing patch surface','irregular source-facing leaf patches')
    if V.name.startswith('scattered-depth'):
        page=page.replace('nine layers of small varied foliage patches','small varied foliage patches scattered throughout the crown depth')
    for before,after in [('masks50/53/63','masks 50/53/63'),('all35,419','all 35,419'),('of7,012','of 7,012'),(':53 and63',': 53 and 63'),('Hidden50','Hidden 50')]:
        page=page.replace(before,after)
    (gallery/'index.html').write_text(page)
    (gallery/'source-pins.json').write_text(json.dumps(pins,indent=2)+'\n')
    freeze={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(gallery.iterdir()) if p.is_file()}
    (gallery/'freeze.json').write_text(json.dumps(freeze,indent=2)+'\n')
    print(gallery)


if __name__=='__main__':main()
