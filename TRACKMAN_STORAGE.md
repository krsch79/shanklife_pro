# TrackMan storage and cleanup (2.1.10)

## Scope and invariants

Keep current scorecards, every returned measurement field, practice activities,
putting/gimme flags, ownership and indoor/outdoor/team classification. No golf
archive or recovered observation expires by age. In particular zero and false
are values, not missing data. Never infer a replacement club or measurement.

The old `partial_responses` policy hashed entire failed response bodies. Changes
to program event logs/context produced new full snapshots for the same golf
entity. November 2026 measurements found about20GB of these snapshots against
about392MB of canonical JSON. Complete response history is not needed for live
rounds, swing data or account authentication.

## New diagnostic policy

`services/trackman_retention.py` stores `trackman-diagnostic-v2` in the existing
`trackman_archives` table/category. The key is stable for source + remote ID,
and every query is separately scoped by user ID. Metadata contains current
error paths, original body hash/byte count, first/last observation and occurrence
count. It never contains a full golf response body. Tiny null-parent control
observations such as `{"me":null}` can remain for debugging.

Each record is at most64KiB, with a48KiB path budget and explicit truncation
metadata. Per user: at most2000records and10MiB, retained90days. Finished/abandoned
sync reports older than90days expire, except the latest run and latest successful
or partial completed run. These rules are independent of golf archive retention.
No compressed full-response cache is enabled by default.

`archive_read` still merges an errored response with prior known canonical values.
Ambiguous shot identities use positional merging; conflicting populated observations
are preserved separately when one canonical record cannot contain both.
Failed parent/node reads that contain actual golf observations use a deduplicated
`recovered_golf` archive, not a growing diagnostic body history. That category is
inspectable/exportable but is never added to current rounds or swing averages.

Canonical JSON uses sorted keys; unchanged payloads do not update the stored
content or its `fetched_at`. The latter is last stored content time, whereas
`trackman_accounts.last_sync_at` is the last completed account check.

## Smaller upstream reads

Program `eventLogs` are excluded and recorded as an explicit context boundary.
Facility/course/player references use identity/display/revision scalars, rather
than every scalar (which previously included large `descriptionFileJson` values).
Measurement-type fallback still retains all scalars, including unknown fields;
the context whitelist must never be applied to launch measurements.

Scorecard indexes request `lastUpdatedAt`/`version` only if the schema supports
them. Scheduled jobs skip unchanged scorecard details only with an explicit
matching update timestamp, an existing canonical record and unchanged schema.
A protocol version alone is insufficient. Missing stamps always cause a detail
read. A full detail refresh runs at least every7days, on schema changes, on first
sync, and for manual UI sync. `scripts/sync_trackman.py --full` forces it too.
Prior coverage gaps remain visible on cached detail reads. Activity types without
a trustworthy revision continue to be read fully; do not claim all roots support
incremental synchronization. Index enumeration/hidden history and pagination
remain complete; missing upstream data never means deleting local golf history.

## Offline compaction

`scripts/compact_trackman_archive.py` creates a new candidate from an immutable,
consistent OFFLINE SQLite backup. It never modifies the source or the running DB:

```sh
python scripts/compact_trackman_archive.py \
  --source '/private/verified-backup/original.sqlite' \
  --candidate '/private/verified-backup/candidate.sqlite' \
  --report '/private/verified-backup/compaction-report.json'
```

The tool copies schema and all non-diagnostic rows, including accounts/tokens,
round projections, manual golf, bookings, users/app access and survey geometries.
Implicit row IDs, explicit IDs, auto-increment sequences, indexes, views and
triggers are preserved. Protected rows are independently hashed and compared.
SQLite integrity and foreign-key checks must agree before a candidate is accepted.

Every legacy response is inspected, not only sampled. Populated golf snapshots
are compared with the current canonical entity under the SAME user/source/ID.
New/different historical golf values are deduplicated into `recovered_golf` without
altering current scorecards/statistics. Measurement and observation coordinates
are retained; volatile software event logs, course-description copies, video-link
history and participant/program metadata are not recovered as golf measurements.
The complete original database remains in the verified off-host backup.

Legacy diagnostic versions become one metadata record per source identity. The
latest observation uses saved time, not merely the highest row ID. Historical
occurrence counts are a lower bound because the previous hash-based policy did
not count repeated identical responses. No live schema migration is required.

## Production cutover

This is a bulk data rewrite: `SHANKLIFE_DATABASE_CHANGES=1`. Take ONE consistent,
verified full database backup off the Pi; do not make an additional full copy on
the SD card. Validate free space before backup/transfer/candidate growth.
For the frozen source, a read-only transaction plus `zstd --long=30 -3` streaming
to an off-host raw SQLite file avoids a second full Pi copy. Reserve enough RAM
for the 1GiB compression window on both machines; verify raw SHA256/bytes and
SQLite integrity after transfer. Never use a raw stream with active writers.

1. Preflight source commit, configured DB path, actual systemd runtime, all open
   DB handles and relevant jobs. Prepare private persistent receipts/rollback.
2. Enable app-local and `/run/shanklife-pro-maintenance.lock` markers, verify
   static503on pro/app/survey hosts. Never change global security maintenance.
3. Quiesce app jobs, stop `shanklife-pro.service` AND `balletour-survey.service`.
   Both use this DB; an inode swap without stopping survey leaves stale handles.
   GolfBox/TrackMan CLI jobs must defer while local maintenance exists.
4. Produce/verify the consistent off-host backup, build and test the candidate.
   Keep snapshot writers stopped until cutover, so no user writes are lost.
5. Save exact old-file identity/ACL manifest. Transfer only the compact candidate,
   verify its SHA256 and apply the original DB ownership/mode/named ACLs.
6. Under maintenance, rename the old DB to the exact rollback path, install the
   verified candidate, deploy the committed source with preserved source ACLs,
   and restart the original services under their existing isolation.
7. Verify original/candidate protected-table hashes, current round/swing counts,
   account state, survey features and local/public runtime health. The original
   DB remains available for immediate rollback until these pass.
8. Release disk only by unlinking the exact old inode after identity/open-handle
   checks and verified off-host backup. No wildcards, other DBs, runtime keys,
   uploads, unrelated backups or global maintenance flags may be touched.
9. Remove per-app flags, verify all affected public hosts, allow jobs to resume,
   push exact deployed source and verify the deployment notification email.

Record precise before/after bytes, removed legacy response count, recovered golf
count, protected hashes, manifest hash and backup receipts privately. Never put
the database, credentials, raw user responses or private backup artifacts in Git.

## Validation

Use Python3.11 and pytest's `security_test_support` plugin. Full Python tests and
`node tests/trackman_swing_math.mjs` must pass. New tests cover repeated partials,
bounded diagnostics, owner isolation, zero/false, unknown measurements/coordinates,
query boundaries, conditional/manual/weekly reads, real historical recovery,
shadow-copy integrity/schema and protected credentials/bookings/survey data.

Independent release QA must additionally verify the real offline candidate,
current per-user statistics and round197, raw/CSV/detail access, diagnostics and
recovery labels, desktop/mobile layouts, actual production service identities,
public versioned assets, account continuity and protected-row invariants.
