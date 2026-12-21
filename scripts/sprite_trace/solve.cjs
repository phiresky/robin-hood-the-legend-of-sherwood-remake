// Run the browser's solver and independent-view check on exported or agent marks.
const fs = require("node:fs");
const { solve, holdout } = require("./geometry.js");
if (!process.argv[2]) throw Error("Usage: node solve.cjs marks.json [pitch]");
const { bank, pitch = 33, traces } = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const degrees = Number(process.argv[3] ?? pitch);
if (!(degrees >= 10 && degrees <= 65)) throw Error("Expected pitch from 10 to 65 degrees");
const poses = {};
for (const [action, frames] of Object.entries(traces)) {
  poses[action] = {};
  for (const [frame, landmarks] of Object.entries(frames)) {
    const pose = poses[action][frame] = {};
    for (const [name, marks] of Object.entries(landmarks)) {
      for (const [d, xy] of Object.entries(marks)) {
        if (!/^(?:[0-9]|1[0-5])$/.test(d) || !Array.isArray(xy) ||
            xy.length !== 2 || !xy.every(Number.isFinite)) {
          throw Error(`Invalid observation in ${action} ${frame} ${name} ${d}`);
        }
      }
      const errors = holdout(marks, degrees);
      pose[name] = {
        fit: solve(marks, degrees),
        withheldCount: errors.length,
        withheldRms: errors.length
          ? Math.sqrt(errors.reduce((sum, e) => sum + e * e, 0) / errors.length)
          : null,
      };
    }
  }
}
console.log(JSON.stringify({ bank, pitch: degrees, poses }, null, 2));
