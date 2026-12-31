# Bug reports

Reviewed 2027-01-01 through row 569 (received 2026-12-30 14:23:31 UTC).
Use the full report ID for deduplication. Row numbers below refer to this snapshot.
For the next pass, compare IDs across the database and backups, including reports
from older builds. Check the build before attributing a regression to this branch.

The VPS runs retention release `c145b55ae` (schema 8) since 2026-12-20.
All 114 live payloads matched the pre-deploy snapshot. Reports have no
automatic expiry or aggregate quota. Monitor free space for the database and
backups. The 100 MiB per-report limit and hourly rate limits remain in force.
The operator list shows only the latest 100.
Recovered historical uploads stay in the private archive.

## January 1 follow-up

The private archive contains 486 uploads (345 native, 139 browser and two
unreadable). Eight were new. The December backups added no missing IDs.

| Rows | Findings and verification |
| --- | --- |
| 562 | A missing Linux installation path now exits with setup guidance and code 2. Checked that no crash upload was queued. |
| 563, 567–568 | Interrupted manifest and mission file reads retry once. Reproduced the animation failure on the December demo. Leicester started on both staged and live builds (`d7863fd732f6`) after interrupting all three reported URLs once each. |
| 564 | Archers with visible enemies but no primary target recheck eligible shots and observe if none qualify. Regression passed. Schema 64 has no migration for exact replay. |
| 565–566 | An unavailable voice line in RanulphSword now completes immediately while queued callbacks retain their order. Tested the reported line ID. The custom mission was unavailable. |
| 569 | Open. The browser reported only “Script error.” before engine startup. Future reports include startup phase, line and column, document readiness and connectivity when available. |

## December 23 follow-up

The private archive contains 478 verified uploads, including 341 native, 135
browser and two unreadable reports. The following 16 uploads are new since
the December 21 review.

| Rows | Findings and verification |
| --- | --- |
| 546 | A build predating the King's Return descriptor rejected its full-game flag. The current descriptor loads. Malformed descriptors now return a launch error instead of panicking (`29ae80e14`). |
| 547–553 | Full-game links requested a missing binding for the v24 demo engine. The launcher now pairs hosted v18 data with `2a5b8370efb1`. Checked Lincoln and Nottingham, including the team needed to avoid immediate defeat. The direct demo link also starts Leicester with all four heroes. |
| 554 | An editable export lacked the base sprite bank. The client now explains which installation to select and exits with code 2 without a crash upload (`29ae80e14`, `248ee2191`). |
| 555–558 | Unavailable CastDrill checkpoints predate the resume fix in `62ab243af`. The automatic resume regression tests passed. |
| 559 | Teleport lost the exact sector identity. Fixed in `102eeec92`. The regression test, 235-frame recording and a variant repeating the sector 24 teleport passed. |
| 560 | The ambiguous mission name `Emb` now lists ten matches and exits with code 2 without a crash upload (`248ee2191`). |
| 561 | An allocation failed while cloning the engine for rollback. Solo browser play skips the 50-frame dense cache and thins old checkpoints (`47c494fca`). Rewind, save/load, seeking and multiplayer tests passed. Monitor recurrence because the device memory limit is unknown. |

## December 21 follow-up

All six new reports were native fatal errors. The private archive now has 462
verified uploads, including 333 native reports (64 bugs, 104 panics, 165 fatal
errors). Browser and unreadable counts are unchanged.

| Rows | Findings |
| --- | --- |
| 540–542 | Intro Duel lacked a script or fighter B04 on earlier builds. Covered by `bc3d25fbc`. |
| 543 | The King's Return lacked its script. Added in `505c5aec0`. |
| 544–545 | Reproduced the missing staff sprite on the Leicester demo. The picker now explains the full-game requirement. Direct launches with Leicester or Lincoln demo files exit 2 before loading sprites or queuing a crash report. Ship the updated descriptor with the client. |

Headless tests advanced 100 frames for Intro Duel on Leicester and GOG, Hooded
Traveller on Leicester and The King's Return on GOG. Graphical runs confirmed
Intro Duel on Leicester and The King's Return on GOG through the opening scene.
Regenerated the outdated April demo locally. Fixed mounted custom-level lookup
and resource selection in `791968b18`. Leicester and both duels advanced 100
frames on the packaged demo. The King's Return correctly returned exit 2.
The engine, full client and level-data library suites passed (4,404, 2,434 and 97 tests respectively).

## Browser follow-up

On 2026-12-21, deployed `bf903f5822e1` with the v24 demo encoded using
libaom 3.15.0. Verified all 136 published files and cache headers. Chromium
reached the Leicester briefing from the public homepage and completed audio
warmup. Both leaderboard links opened Lincoln using their archived viewers.
Keep the [split deployment](../wasm-www/deploy/split-release.md) in place
until the archived and current assets can be published together.

Checked all 127 browser uploads. The previous default build `9137a1cbaf70`
accepts the v23 boot file but fails decoding the Leicester mission. The data
predates two extra fields in the door and sound records. Chromium reached the
mission with `?replay=bb5fb2a90929` using the same v23 data. Keep that generation
for archived builds. The staging check accepted the new demo and rejected
a damaged mission with an intact header.

| Reports | Finding |
| ---: | --- |
| 87 | Resize notifications. Layout updates already run outside observer delivery. |
| 20 | Ten panic/trap pairs. Speech, layerless presentation and patch selection covered by `21743e6c4`, `448327829` and `82134d211`. |
| 8 | 497–504. Parallel boot and replay preparation no longer need AbortSignal.any. |
| 6 | 243, 261–262, 505, 538–539. Retry a dropped preload once. Two generic load errors lack stacks. |
| 2 | 13, 46. Aborted operations. Keep reporting unexpected cancellations. |
| 1 | 468. An unsupported Brotli decoder now falls back to HTTP compression. |
| 1 | 45. GPU submission allocation failed. Memory pressure source unknown. |
| 1 | 524. Requested build manifest missing. Preserve explicit version selection. |
| 1 | 535. The log behind “Script error” matches the reproduced Leicester mission decode failure exactly. The shell now displays and reports the fatal error. |

## First-pass coverage through row 539

The 114 then-live reports, 326 additional reports from server backups and 16 from
unused database pages yielded 456 distinct payloads verified against their SHA-256
IDs. The WAL added none. Of these, 327 are native (64 bugs, 104 panics, 159 fatal
errors), 127 browser reports were initially deferred and two gzip uploads are unreadable.
Of 83 gaps in rows 1–539, earlier audits describe 47 native reports and one more
unreadable upload. Five more IDs survive only as unverified fragments. Rows 334 and 337 have no
readable description, 339 suggests a desync at frame 7175, 355 suggests an
empty melee animation conversion table and 372 is a browser error. These
fragments are excluded from the counts below. The remaining 30 gaps have no ID.

| Native reports | Primary disposition |
| ---: | --- |
| 94 | Prior fixes located in source |
| 24 | Patched in this pass |
| 22 | Partial mitigation or uncertain reproduction |
| 21 | Queued for the second pass |
| 12 | Need input replay or campaign bytes |
| 67 | Missing or incompatible game data, overlays or custom content |
| 35 | Display, window backend or keyboard library |
| 19 | Legacy save, replay or asset format |
| 14 | Secondary exit reports |
| 11 | Fork-specific defects addressed there |
| 8 | Expected rejection of invalid input |

Counts include repeated submissions. A source fix does not establish that the exact
reported session was replayed. Keep raw payloads, logs, saves and replay data private.

## Second pass

| Rows | Evidence, changes and remaining checks |
| --- | --- |
| 336, 340, 489 | Reproduced all three client hashes from snapshots. Achievement promotion alone yielded each host hash. For 489, used fork revision `114e438b5deb` with RHNS19 and replay schema 81. Local rollback restores promotion for the same attempt. |
| 388, fragment 339 | **Open.** Reproduced the client at frame 2975 from two checkpoints. The last matching hash was at 2950. Command timing, seat order and speech did not explain the host hash. Need the host recording. New paired logs record nine subsystem hashes every 25 frames for comparison with `scripts/validation/multiplayer_desync.py`. For 339 the recovered log shows victory followed by rollback at 7150 and desync at 7175, consistent with 336. The replay stops at 6060, so this remains unconfirmed. |
| 338, 387, 389, 407 | Campaign reconnect retains the authenticated peer and refreshes mission settings. Fixed duplicate start messages. A native loopback test verified seat recovery, snapshot restoration, start and input echo across missions. Fixed peer achievement finalization and a debriefing pause in `84abcd9df`. Two graphical clients advanced Lincoln to Nottingham with synchronized WIN and local forwarding. After rollback and reconnect, seat and input survived. Nine hashes matched, one comparison was missed, zero desyncs. A host-only cheat caused a recoverable mismatch. Headless mission changes remain unsupported. |
| 373, 515, 534, 536 | Clear obsolete speech after loading, retain empty advancing frames and recognize echoed host terminal commands. Added regression cases. Missing recordings prevent exact confirmation. |
| 525, 527–529, 533 | Logs show two or five characters assigned and only seat zero connected. Both party sizes passed regression tests. Restore guests only on an exact hash match. Frame-zero multiplayer mismatches now suggest the original host nickname. Need recordings to confirm the cause. |
| 393, 414, 421, 429–432, 463 | Reject locked choices and repeated transitions. 414 and 421 show a failed attempt followed by restore and victory. Distinguish retries and replay links by completion time. Unknown or identical times still conflict. Older clients may reject profiles with same-sequence retries. |
| 259, fragment 355 | Report invalid York placement slot 168 at load. Skip melee proposals missing startup timing. Need the affected level and actor to verify the historical triggers. |
| 264–265 | **Open.** GOG and Linux matched through frames 289 and 302 and 175 further idle ticks. At gate 31 the base was occluded but the raised check passed in both reconstructions. Added both observation heights and failure reasons to guard diagnostics. Need affected Steam data. |
| 427, installation errors | Explain relay DNS failures and where to extract the bundled core overlay. External outages and missing files require local remediation. |
| 401–406, 418, 446, 449, 451, 454, 458 | Accept mission.json through archive validation. Identify detached chunks and include schema and byte count on campaign decode failure. Suspect fork-specific layouts in schemas 76 and 77. New reports retain admitted playback timelines within budget and fingerprint rejected payloads with valid headers. Still need historical inputs and matching builds. |

The native executable built successfully. The engine library (4,403 passed,
78 ignored), full client (2,352 passed, 28 ignored), multiplayer client library
(2,372 passed, 26 ignored) and replay format (29 passed) had no failures.
The client suites overlap. No client release yet.

## Earlier fixes and remaining limits

- **Sherwood speech** (391–392, 435–437, 509). Include resident voices after the deployment team clears. Reports 437 and 509 lack a complete save. Silent rollback also keeps pending speech intact.
- **Save integrity** (438–440). Guard manual and automatic capture against an active profile pointing to another map. The identical damaged save still needs replacement. Report 335 confirms Day to Night adds 27 shadow sectors (189 to 216). Restore matching data, never resize the grid. 263 has the reverse counts on the same map. In 254 the client loaded 22 shadow sectors, matching the 324 to 346 difference. Neither has a source snapshot. Explain mismatched lighting during network admission.
- **Campaign** (487–488). Protect practice return state.
- **Replay** (399–400, 412, 415–416, 419–420, 536). Journal popup dismissals in new recordings. Interactive, headless and RPC playback return errors for missing terminal updates. Historical ID `a81b62ae24ee` has the same terminal failure.
- **Client** (350–354, 357, 447–448, 450, 506). Handle missing sprite offsets, short briefing text, canonical manifest paths and occluded GPU uploads. Recheck on Windows/Wine and macOS.
- **Fork** (461, 464–467, 469, 475, 478–479, 495–496). Save fields and outline allegiance differ. See fork commits `e2cfe7f59`, `1be7460ea` and `8c06b4e65`.

Checked at `eede139ba` with the full client, verifier and highscore suites,
the engine, assets, codecs, data I/O and level-data library suites, plus the
headless Vulkan contract on a software adapter. Client fixes await release.

Earlier evidence is in the October [6](diagnostic-audit-2026-10-06.json),
[7](diagnostic-audit-2026-10-07.json), [9](diagnostic-audit-2026-10-09.json),
[13](diagnostic-audit-2026-10-13.json) and [19](diagnostic-audit-2026-10-19.json) audits.

## Fork review

Screened 1,336 commit subjects in [DataHoarder6's branch](https://github.com/DataHoarder6/robin-hood-the-legend-of-sherwood-remake/compare/85aa8699b645...6b2f5f487c27)
and inspected selected diffs. The review grouped 281 network and replay, 256
campaign and save, 263 gameplay, 153 platform and 383 operational changes.
Kept local save and replay versions. Applied seek window limits
(`a891e1ee5f7a`) and snapshot round-trip coverage (`88ad54dcad0e`). Adapted
interrupted attachment handling (`ead01aff1e36`) to keep complete native records.
Avoid importing the automatic story
rescue table (`078f419325dc`) into normal victories. It belongs to cheat wins.
