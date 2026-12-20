# Native bug reports

Reviewed 2026-12-20 through row 539 (received 2026-12-19 06:30:20 UTC).
Use the full report ID for deduplication. Row numbers below refer to this snapshot.
For the next pass, compare IDs across the database and backups, including reports
from older builds. Check the build before attributing a regression to this branch.

The VPS runs retention release `c145b55ae` (schema 8) since 2026-12-20.
All 114 live payloads matched the pre-deploy snapshot. Reports have no
automatic expiry or aggregate quota. Monitor free space for the database and
backups. The 100 MiB per-report limit and hourly rate limits remain in force.
The operator list shows only the latest 100.
Recovered historical uploads stay in the private archive.

## First-pass coverage

The 114 current reports, 326 additional reports from server backups and 16 from
unused database pages yielded 456 distinct payloads verified against their SHA-256
IDs. The WAL added none. Of these, 327 are native (64 bugs, 104 panics, 159 fatal
errors), 127 browser reports are deferred and two gzip uploads are unreadable.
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
| 388, fragment 339 | **Open.** Reproduced the client at frame 2975 from two checkpoints. Neither command order nor speech explains the host hash. No matching host recording among 327 native reports. 339 lacks a snapshot. |
| 338, 387, 389, 407 | Campaign reconnect retains the authenticated peer and refreshes mission settings. Fixed duplicate start messages. A native loopback test verified seat recovery, snapshot restoration, start and input echo across missions. Full graphical map reload remains unverified. Headless mission changes remain unsupported. |
| 373, 515, 534, 536 | Clear obsolete speech after loading, retain empty advancing frames and recognize echoed host terminal commands. Added regression cases. Missing recordings prevent exact confirmation. |
| 525, 527–529, 533 | Logs show two or five characters assigned and only seat zero connected. Both party sizes passed regression tests. Restore guests only on an exact hash match. Need recordings to confirm the cause. |
| 393, 414, 421, 429–432, 463 | Reject locked choices and repeated transitions. 414 and 421 show a failed attempt followed by restore and victory. Distinguish retries and replay links by completion time. Unknown or identical times still conflict. Older clients may reject profiles with same-sequence retries. |
| 259, fragment 355 | Report invalid York placement slot 168 at load. Skip melee proposals missing startup timing. Need the affected level and actor to verify the historical triggers. |
| 264–265 | **Open.** Neither Nottingham reconstruction failed with GOG data. Added both observation heights and failure reasons to guard diagnostics. Need affected Steam data. |
| 427, installation errors | Explain relay DNS failures and where to extract the bundled core overlay. External outages and missing files require local remediation. |
| 401–406, 418, 446, 449, 451, 454, 458 | Accept mission.json through archive validation. Identify detached chunks and include schema and byte count on campaign decode failure. Still need exact inputs and matching builds. |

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
