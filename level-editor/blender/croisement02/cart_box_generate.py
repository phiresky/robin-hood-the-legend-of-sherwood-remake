"""Launch the existing repository provider workflow against the frozen approved box input."""
import hashlib,json,subprocess
from pathlib import Path
WORKER=Path(__file__).resolve().parents[3]
ROOT=Path.cwd()
directory=WORKER/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart/box-approved-texture-generation-v1'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
a=json.loads((directory/'approval.json').read_text())
assert a['receipt_sha256']=='2fb856ec4708f935ca1ac6f7a5a39204f0b010b16c92c90c9152a84b96f6bdf0'
assert a['input_sha256']==sha(directory/'input.png')
aux=json.loads((directory/'auxiliary-references.json').read_text())
assert aux['input_sha256']==a['input_sha256'] and aux['lighting_sha256']==sha(directory/'solid.png')
for r in aux['references']:assert sha(directory/r['file'])==r['sha256']
command=['node',str(ROOT/'level-editor/pipeline/src/refinement/generate-textures.ts'),str(directory),'--generate','--provider','openrouter','--prompt-variant','short','--no-mask','--lighting-reference',str(directory/'solid.png'),'--auxiliary-references',str(directory/'auxiliary-references.json'),'--prompt-suffix',(directory/'prompt-suffix.txt').read_text().strip()]
subprocess.run(command,check=True,cwd=ROOT)
