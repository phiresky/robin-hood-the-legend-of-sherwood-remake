// Offline replay of the packet-v5 see-through rules on a finished packet run (its screenshots + exported probe evidence).
// map rectangle taken as the installed C3 terrain (x 0..1408, z 0..960/sin35) when the evidence predates v5.
// Usage: node tools/replay_probe_v5.mjs <browser-result/artifacts> <out.json>
import { readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
const [dir, outFile] = process.argv.slice(2);
const { decode } = await import(pathToFileURL('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/app/node_modules/fast-png/lib/index.js').href);
const ev = JSON.parse(await readFile(join(dir, 'mission-states-proof.json'), 'utf8')).evidence;
const mul = (m, v) => [0, 1, 2, 3].map(r => m[r] * v[0] + m[4 + r] * v[1] + m[8 + r] * v[2] + m[12 + r] * v[3]);
const unproject = (cam, x, y, z) => { const a = mul(cam.world, mul(cam.projectionInverse, [x, y, z, 1])); return [a[0] / a[3], a[1] / a[3], a[2] / a[3]]; };
const rows = [], sites = {};
for (const p of ev.probes) {
  const img = decode(await readFile(join(dir, p.capture + '.png'))), ch = img.channels, W = img.width, d = p.dpr;
  const own = decode(Buffer.from(p.owner.dataURL.split(',')[1], 'base64')), och = own.channels;
  const [cl, ct, cw, chh] = p.canvas, F = p.footprint, ax = F.axis, oth = [0, 1, 2].filter(k => k !== ax);
  const map = p.map ?? { min: [0, 0], max: [1408, 960 / Math.sin(35 * Math.PI / 180)] };
  const x0 = Math.max(0, Math.floor(p.rect[0] * d)), y0 = Math.max(0, Math.floor(p.rect[1] * d)), x1 = Math.min(W, Math.ceil(p.rect[2] * d)), y1 = Math.min(img.height, Math.ceil(p.rect[3] * d));
  let owned = 0, through = 0, ownedMag = 0, ownedMagV4 = 0, offMap = 0;
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) {
    const cssx = x / d, cssy = y / d, ox = Math.floor((cssx - cl) / cw * own.width), oy = Math.floor((cssy - ct) / chh * own.height);
    const at = (xx, yy) => xx >= 0 && yy >= 0 && xx < own.width && yy < own.height && own.data[(yy * own.width + xx) * och] > 127;
    if (at(ox, oy)) owned++;
    const i = (y * W + x) * ch; if (!(img.data[i] > 245 && img.data[i + 1] < 12 && img.data[i + 2] > 245)) continue;
    const nx = (cssx + 0.5 / d - cl) / cw * 2 - 1, ny = 1 - (cssy + 0.5 / d - ct) / chh * 2;
    const a = unproject(p.camera, nx, ny, -1), b = unproject(p.camera, nx, ny, 1), t = (F.plane - a[ax]) / (b[ax] - a[ax]), g = [0, 1, 2].map(k => a[k] + t * (b[k] - a[k]));
    const inFoot = t >= 0 && oth.every(k => g[k] >= F.min[k] && g[k] <= F.max[k]);
    const inMap = t >= 0 && g[oth[0]] >= map.min[0] && g[oth[0]] <= map.max[0] && g[oth[1]] >= map.min[1] && g[oth[1]] <= map.max[1];
    const interior = [-1, 0, 1].every(dy => [-1, 0, 1].every(dx => at(ox + dx, oy + dy)));
    if (inFoot) through++; if (at(ox, oy)) ownedMagV4++; if (interior && inMap) ownedMag++; if (!inMap) offMap++;
  }
  const status = owned >= 50 ? (through + ownedMag === 0 ? 'OBSERVED_SEALED' : 'OBSERVED_SEE_THROUGH') : 'NOT_OBSERVABLE';
  rows.push({ capture: p.capture, site: p.site, owned_px: owned, through_cap_footprint_px: through, v4_magenta_on_owned_px: ownedMagV4, v5_magenta_on_owned_interior_in_map_px: ownedMag, magenta_off_map_px: offMap, status });
  const s = (sites[p.site] ??= { site: p.site, observed: 0, sealed: 0, see_through: [], game_observed: false });
  if (status !== 'NOT_OBSERVABLE') { s.observed++; if (/-game-probe$/.test(p.capture)) s.game_observed = true; }
  if (status === 'OBSERVED_SEALED') s.sealed++; if (status === 'OBSERVED_SEE_THROUGH') s.see_through.push(p.capture);
}
for (const s of Object.values(sites)) s.proven = !s.see_through.length && s.game_observed && s.observed >= 5;
await writeFile(outFile, JSON.stringify({ status: 'OFFLINE_REPLAY_OF_V5_RULES_ON_V4_RUN', source: dir, sites: Object.values(sites), rows }, null, 1) + '\n');
console.log(JSON.stringify(Object.values(sites).map(s => [s.site, s.observed, s.sealed, s.see_through.length, s.proven])));
