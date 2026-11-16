"""Bank 052/053/054 APPEARANCE gallery (no approval implied). python3 -I build_gallery.py

Reads <work>/review-v1.json (per-card strict self-review written by hand after viewing every
sheet), copies card images into gallery-v1/assets/<id>/, writes gallery-v1/manifest.json (status
AWAITING_USER_DECISION; sha256 pins of every image, model and evidence file) and index.html. One
appearance card per group plus a whole-bank context figure (context only, not a decision). Held
cards are listed with reasons and what would unblock them; they are not part of the ask.
"""
import hashlib, html, json, shutil
from pathlib import Path

WT = Path(__file__).resolve().parents[4]
WORK = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1/bank-appearance-oct23-v1'
G = WORK / 'gallery-v1'


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    assert not G.exists(), 'Gallery exists; build a new version'
    review = json.loads((WORK / 'review-v1.json').read_text())
    G.mkdir()
    cards, held, context = [], [], []
    for card in review['cards']:
        d = G / 'assets' / card['id']; d.mkdir(parents=True)
        imgs = []
        for im in card['images']:
            src = WORK / im['src']; dst = d / src.name; shutil.copyfile(src, dst)
            imgs.append(dict(path=dst.relative_to(G).as_posix(), sha256=sha(dst), caption=im['caption']))
        out = {k: v for k, v in card.items() if k not in ('images', 'models', 'evidence')}
        out['images'] = imgs
        out['models'] = [dict(path=str(WORK / m), sha256=sha(WORK / m)) for m in card.get('models', [])]
        out['evidence'] = [dict(path=str(WORK / e), sha256=sha(WORK / e)) for e in card.get('evidence', [])]
        (context if card.get('context') else held if card['status'].startswith('HELD') else cards).append(out)
    manifest = dict(status='AWAITING_USER_DECISION', user_approval=False, no_approval_inferred=True, no_canonical_writes=True,
                    no_publication=True, scope='appearance only (bank 052/053/054); geometry already user-approved and unchanged',
                    generation=review['generation'], verification=review['verification'], cards=cards, held=held, context=context)
    (G / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    e = html.escape
    parts = ['<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
             '<title>Croisement03 bank appearance</title><style>',
             ':root{--bg:#f4f4f2;--fg:#111;--card:#fff;--line:#bbb;--held:#fff3f0;--ask:#eef6ff}',
             '@media (prefers-color-scheme: dark){:root{--bg:#161616;--fg:#eee;--card:#222;--line:#555;--held:#3a2522;--ask:#1d2a3a}}',
             'body{font:14px/1.45 system-ui,sans-serif;margin:16px;background:var(--bg);color:var(--fg)}h2{margin-top:28px;border-bottom:2px solid var(--line)}',
             '.card{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:12px;margin:14px 0}',
             '.card img{max-width:100%;border:1px solid #888;display:block;margin:6px 0}.cap{font-size:12px;opacity:.8}',
             '.held{background:var(--held)}.ask{background:var(--ask);padding:6px;border-left:4px solid #369}.scope{font-weight:600}',
             'code{font-size:12px;word-break:break-all}ul{margin:4px 0 4px 18px}</style></head><body>',
             '<h1>Croisement03 bank 052 / 053 / 054 - appearance candidates</h1>',
             f'<p>{e(review["intro"])}</p>']
    for title, rows, cls in (('Decisions asked', cards, 'card'), ('Held (not asked)', held, 'card held'), ('Context (no decision)', context, 'card')):
        if not rows: continue
        parts.append(f'<h2>{e(title)}</h2>')
        for c in rows:
            parts.append(f'<div class="{cls}" id="{e(c["id"])}"><h3>{e(c["title"])}</h3><div class="scope">Scope: {e(c["scope"])} - status {e(c["status"])}</div>')
            if c.get('asks'): parts.append(f'<div class="ask">Decision asked: {e(c["asks"])}</div>')
            if c.get('held_reasons'):
                parts.append('<b>Held because:</b><ul>' + ''.join(f'<li>{e(r)}</li>' for r in c['held_reasons']) + '</ul>')
                parts.append('<b>Would unblock:</b><ul>' + ''.join(f'<li>{e(r)}</li>' for r in c.get('unblock', [])) + '</ul>')
            parts.append(f'<p><b>Self-review:</b> {e(c["self_review"])}</p><ul>' + ''.join(f'<li>{e(n)}</li>' for n in c.get('notes', [])) + '</ul>')
            for im in c['images']:
                parts.append(f'<div class="cap">{e(im["caption"])}</div><img src="{e(im["path"])}" alt="{e(im["caption"])}">')
            parts.append('<div>' + ''.join(f'<code>{e(m["path"])} sha256 {m["sha256"]}</code><br>' for m in c['models']) + '</div></div>')
    parts.append('</body></html>')
    (G / 'index.html').write_text('\n'.join(parts) + '\n')
    print(json.dumps(dict(manifest_sha256=sha(G / 'manifest.json'), index_sha256=sha(G / 'index.html'), cards=len(cards), held=len(held), context=len(context))))


if __name__ == '__main__':
    main()
