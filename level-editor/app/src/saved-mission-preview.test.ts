import test from "node:test";
import assert from "node:assert/strict";
import { savedMissionPreviewSource } from "./saved-mission-preview.ts";

test("reopen resolves source map while preserving all authored mission edits", async () => {
  const document = { map: "custom-copy", sourceMap: "croisement02", mission: {
    importedFrom: "Tac19_FoB_EC", soldiers: [{ id: "edited", position: [99, 42] }],
    spawnPoints: [{ id: "custom-spawn" }], importWarnings: ["retained warning"],
  }};
  const original = JSON.stringify(document), missionIdentity = document.mission;
  const source = { name: "Tac19_FoB_EC", map: "Croisement02", data: { targets: [{ filename: "flag" }] } };
  let reads = 0;
  assert.equal(await savedMissionPreviewSource(document as never, async name => {
    reads++; assert.equal(name, "Tac19_FoB_EC"); return source;
  }), source);
  assert.equal(reads, 1); assert.equal(document.mission, missionIdentity);
  assert.equal(JSON.stringify(document), original);
});
test("map without imported mission does not request source data", async () => {
  assert.equal(await savedMissionPreviewSource({ map: "croisement02" } as never, async () => {
    throw new Error("unexpected read");
  }), null);
});
test("mismatched source map fails rather than attaching unrelated scenery", async () => {
  await assert.rejects(savedMissionPreviewSource({ map: "croisement02", mission: { importedFrom: "wrong" } } as never,
    async () => ({ name: "wrong", map: "York", data: {} })), /belongs to York/);
});
test("source read failure is explicit and authored mission remains intact", async () => {
  const document = { map: "croisement02", mission: { importedFrom: "missing", custom: 42 } };
  const before = JSON.stringify(document);
  await assert.rejects(savedMissionPreviewSource(document as never, async () => { throw Error("missing source"); }), /missing source/);
  assert.equal(JSON.stringify(document), before);
});
