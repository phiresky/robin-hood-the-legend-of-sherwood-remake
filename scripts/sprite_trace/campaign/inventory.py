"""Write a self-contained, searchable snapshot of the campaign frame review."""

import argparse
import base64
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

from repair_cast import family

FIELDS = [
    "bank",
    "action",
    "id",
    "kind",
    "poses",
    "directions",
    "entries",
    "ticks",
    "team",
    "compared",
    "original_fit",
    "candidate",
    "retained",
    "final_fit",
    "lowest_iou",
    "direction",
    "frame",
]


def scores(path, frames):
    if not path.exists():
        return {}
    values = defaultdict(list)
    with path.open() as stream:
        for record in csv.DictReader(stream):
            action = record["action"]
            frames.setdefault(action, bytearray()).extend(
                (
                    int(record["direction"]),
                    int(record["frame"]),
                    round(100 * float(record["iou"])),
                    min(255, round(4 * float(record["max_extent_px"]))),
                )
            )
            values[action].append(
                (float(record["iou"]), int(record["direction"]), int(record["frame"]))
            )
    return {
        action: (len(data), round(mean(v[0] for v in data), 4), *min(data))
        for action, data in values.items()
    }


def inventory(roster, root, matrix, baseline=None):
    for bank, info in roster.items():
        frames = {}
        before = scores((baseline or root / "before") / (bank + ".csv"), frames)
        final_frames = {}
        after = scores(root / "after" / (bank + ".csv"), final_frames)
        proposals = root / "candidate" / (bank + ".json")
        edits = json.loads(proposals.read_bytes()) if proposals.is_file() else {}
        decisions = root / "decisions" / (bank + ".csv")
        kept = {}
        if decisions.exists():
            with decisions.open() as stream:
                kept = {r["action"]: int(r["accepted"]) for r in csv.DictReader(stream)}
        for action, clip in info["actions"].items():
            count, old, *worst = before.get(action, (0, "", "", "", ""))
            end, new, *final = after.get(action, (0, ""))
            if count not in (0, clip["entries"]) or end not in (0, clip["entries"]):
                raise ValueError(f"{bank}/{action}: incomplete audit")
            matrix.append(
                [
                    base64.b64encode(group.get(action, b"")).decode()
                    for group in (frames, final_frames)
                ]
            )
            yield [
                bank,
                action,
                clip["id"],
                "Transition" if action.startswith("Transition") else "Action",
                clip["poses"],
                clip["directions"],
                clip["entries"],
                clip["ticks"],
                family(bank),
                count,
                old,
                len(edits.get(action, [])),
                kept.get(action, ""),
                new,
                *(final if end else worst),
            ]


HTML = """<!doctype html><meta charset=utf-8><title>Campaign animation inventory</title>
<style>
dialog{background:#121b1b;color:#e3e7df;border:1px solid #557b6b;max-width:92vw}
dialog::backdrop{background:#000b}dialog td{padding:1px}dialog a{display:block;color:white;text-decoration:none;padding:4px;text-align:center}
body{background:#121b1b;color:#e3e7df;font:15px system-ui;margin:2em}
h1{font:36px Georgia}p,small{color:#b4c5c2}input,select,button{padding:.7em;margin:4px;
background:#243637;border:1px solid #536963;color:inherit;border-radius:4px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th{position:sticky;top:0;background:#233432;cursor:pointer}td,th{text-align:left;padding:.6em}
td{border-bottom:1px solid #304040}tr:hover{background:#284041}b,th{color:#ecc888}a{color:#98e9c2}
</style><h1>Campaign animation inventory</h1>
<p>One row per character clip. A pose is one time step. A view is one pose in one direction.
Ticks run at 25 per second. Click a heading to sort.</p>
<input id=q placeholder="Search bank or clip"><select id=bank><option value="">All banks</option></select>
<select id=kind><option value="">Actions and transitions</option><option>Action</option><option>Transition</option></select>
<select id=state><option>All stages</option><option>Awaiting comparison</option><option>Compared</option>
<option>Proposed edits</option><option>Retained edits</option><option>Below 50% final overlap</option></select>
<label id=compareLabel hidden><input type=checkbox id=compare> Open enlarged sprite comparisons</label>
<p id=counts></p><small>Before and after show mean silhouette overlap across all views.
Proposed and retained refer to the last animation pass. Earlier changes to the mesh and motion may also affect overlap.
Click a pose count for the frame grid, or a clip for the lowest-overlap frame in the local viewer. Frames and directions start at zero. A dash means no result yet. Scores cannot verify finger contact or prop orientation.</small>
<p><button id=prev>Previous</button><span id=page></span><button id=next>Next</button></p>
<dialog id=detail><button onclick="this.parentNode.close()">Close</button><b id=caption></b>
<p>Column = frame · row = facing. Higher overlap is greener. Hover for the edge error.
Click a cell to inspect the pose in the local viewer.</p>
<div id=matrix></div></dialog>
<table><thead><tr id=titles></tr></thead><tbody id=grid></tbody></table>
<script>
const data=DATASET, el=id=>document.getElementById(id);
const traces=MATRIX, lookup=new Map(data.map((r,i)=>[r,i]));
el('compareLabel').hidden=!HAS_SHEETS;
el('compare').onchange=()=>show(offset);
function poseURL(r,d,k){
 if(el('compare').checked)return 'compare.html?'+new URLSearchParams({bank:r[0],clip:r[1],direction:d,frame:k});
 return '../cast/CastViewer/index.html?'+new URLSearchParams({bank:r[0],clip:r[1],direction:d%16,frame:k});
}
function detail(r){
 const [before,after]=traces[lookup.get(r)].map(atob), values=after||before;
 el('caption').textContent=r[0]+' · '+r[1]+(after?' · reviewed':' · initial');
 const table=document.createElement('table');
 el('matrix').replaceChildren(table);
 let tr=table.insertRow();tr.insertCell();
 for(let k=0;k<r[4];k++)tr.insertCell().textContent=k;
 const dirs=new Map();
 for(let i=0;i<values.length;i+=4){
  const d=values.charCodeAt(i), k=values.charCodeAt(i+1), score=values.charCodeAt(i+2);
  if(!dirs.has(d)){tr=table.insertRow();tr.insertCell().textContent='D'+d;dirs.set(d,tr)}
  const a=document.createElement('a');
  a.textContent=score+'%'; a.style.background='hsl('+Math.max(0,Math.min(145,(score-22)*2.5))+' 46% 25%)';
  a.title='D'+d+' frame '+k+' · '+before.charCodeAt(i+2)+'% → '+score+'% · max edge error '+values.charCodeAt(i+3)/4+' px';
  a.target='_blank';a.rel='noopener';a.href=poseURL(r,d,k);
  dirs.get(d).insertCell().append(a);
 }
 el('detail').showModal();
}
let offset=0,sortBy=0,sign=1;
for(const b of new Set(data.map(r=>r[0])))el('bank').add(new Option(b,b));
['Bank','Clip','ID','Type','Poses','Directions','Views','Ticks','Group','Compared','Before','Proposed','Retained','After','Lowest','Direction','Frame'].forEach((label,i)=>{
 let th=document.createElement('th');th.textContent=label;el('titles').append(th);
 th.onclick=()=>{sign=sortBy===i?-sign:1;sortBy=i;show(0)};
});
function show(start){
 const s=el('q').value.toLowerCase(),b=el('bank').value,k=el('kind').value;
 let rows=data.filter(r=>(!b||b===r[0])&&(!k||k===r[3])&&(r[0]+' '+r[1]).toLowerCase().includes(s)
 &&[true,!r[9],r[9],r[11],r[12]===1,r[13]!==''&&r[13]<.5][el('state').selectedIndex]);
 rows.sort((a,b)=>a[sortBy]===b[sortBy]?0:sign*(a[sortBy]>b[sortBy]?1:-1));
 const sum=i=>rows.reduce((t,r)=>t+r[i],0).toLocaleString('en-US');
 el('counts').textContent=new Set(rows.map(r=>r[0])).size+' banks · '+rows.length+' clips · '+sum(4)+' poses · '+sum(9)+' of '+sum(6)+' directional frames compared';
 offset=Math.max(0,Math.min(start,Math.floor(Math.max(0,rows.length-1)/100)*100));
 el('page').textContent=' '+(offset/100+1)+' / '+Math.max(1,Math.ceil(rows.length/100))+' ';
 el('grid').replaceChildren();
 for(const r of rows.slice(offset,offset+100)){
  let tr=el('grid').insertRow();
  r.forEach((v,i)=>tr.insertCell().textContent=v===''?'—':i===12?(v?'Yes':'No'):[10,13,14].includes(i)?(v*100).toFixed(1)+'%':v);
  const a=document.createElement('a');
  a.textContent=r[1];a.target='_blank';a.rel='noopener';
  a.href=poseURL(r,r[15],r[16]||0);
  if(r[9]){const btn=document.createElement('button');btn.textContent=r[4];btn.onclick=()=>detail(r);tr.cells[4].replaceChildren(btn)}
  tr.cells[1].replaceChildren(a);
 }
}
for(const id of ['bank','kind','state','q'])el(id).oninput=()=>show(0);
el('prev').onclick=()=>show(offset-100);el('next').onclick=()=>show(offset+100);show(0);
</script>"""


def build(roster, root, baseline=None):
    matrix = []
    rows = list(inventory(roster, root, matrix, baseline))
    with (root / "inventory.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELDS)
        writer.writerows(rows)
    (root / "inventory.html").write_text(
        HTML.replace("HAS_SHEETS", json.dumps((root / "compare.html").is_file()))
        .replace("MATRIX", json.dumps(matrix))
        .replace("DATASET", json.dumps(rows).replace("<", "\\u003c"))
    )
    for name in sorted({r[8] for r in rows}):
        group = [r for r in rows if r[8] == name]
        print(
            name,
            len({r[0] for r in group}),
            len(group),
            sum(r[4] for r in group),
            sum(r[6] for r in group),
        )
    print("Compared", sum(r[9] for r in rows), "of", sum(r[6] for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--roster", type=Path, default=Path("work/roster.json"))
    parser.add_argument(
        "--baseline",
        type=Path,
        help="Directory of per-bank frame CSVs for the comparison",
    )
    args = parser.parse_args()
    build(json.loads(args.roster.read_bytes()), args.root, args.baseline)
