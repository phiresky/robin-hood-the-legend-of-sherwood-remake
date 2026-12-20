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

## Coverage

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
| 21 | Open investigations below |
| 12 | Need input replay or campaign bytes |
| 67 | Missing or incompatible game data, overlays or custom content |
| 35 | Display, window backend or keyboard library |
| 19 | Legacy save, replay or asset format |
| 14 | Secondary exit reports |
| 11 | Fork-specific defects addressed there |
| 8 | Expected rejection of invalid input |

Counts include repeated submissions. A source fix does not establish that the exact
reported session was replayed. Keep raw payloads, logs, saves and replay data private.

## Next investigations

| Priority | Rows | Next evidence or test |
| --- | --- | --- |
| High | 336, 340, 388, 489 | Compare host and client state around frames 9200, 5350, 2975 and 100. Only client evidence available. Check rollback with and without a mixer. |
| High | 338, 387, 389, 407 | Reconnect across a mission transition and trace seat, seed, mission and BeginSim acknowledgements. Preserve identity checks. |
| High | 373, 393 | Replay a restore followed by stale speech admission. Separately reproduce selection of locked mission 10 outside practice. |
| High | 515, 525, 527–529, 533–534 | Obtain pre-assembly chunks for two one-frame gaps and five frame-zero save-marker mismatches. Compare the saved state before advancing. |
| Medium | 259, 264–265 | Need affected York sparse soldier slot and Nottingham visibility fixtures. Standard data did not reproduce. |
| Medium | 427 | Check relay reachability at lobby launch. |
| Awaiting input | 401–406, 418, 446, 449, 451, 454, 458 | Obtain the exact replay files for missing header versions and campaign decode failures. |

## Fixes and remaining limits

- **Sherwood speech** (391–392, 435–437, 509). Include resident voices after the deployment team clears. Reports 437 and 509 lack a complete save. Silent rollback also keeps pending speech intact.
- **Save integrity** (438–440). Guard manual and automatic capture against an active profile pointing to another map. The identical damaged save still needs replacement. Report 335 confirms Day to Night adds 27 shadow sectors (189 to 216). Restore matching data, never resize the grid. Check 254 and 263 independently.
- **Campaign** (414, 421, 429–432, 463, 487–488). Preserve prior history on conflict and protect practice return state. The source of conflicting attempts remains open.
- **Replay** (399–400, 412, 415–416, 419–420, 536). Journal popup dismissals in new recordings. A missing terminal update now returns an error. Investigate the writer if it recurs. Historical ID `a81b62ae24ee` has the same terminal failure.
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
Kept local save and replay versions. Revisit bounded seek decompression
(`a891e1ee5f7a`), interrupted diagnostic attachments (`ead01aff1e36`) and
snapshot round trips (`88ad54dcad0e`). Avoid importing the automatic story
rescue table (`078f419325dc`) into normal victories. It belongs to cheat wins.
