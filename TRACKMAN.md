# TrackMan integration

Shanklife Pro archives its user's TrackMan golf history separately from existing
outdoor `Round` records. The private archive preserves the original returned
JSON before creating a conservative statistics projection. Legacy rounds remain
outdoor; TrackMan `SIMULATOR_BAY` CoursePlay scorecards are simulator rounds.
Unknown bay kinds, practice and closest-to-pin remain in the archive. Team rounds are shown in history but excluded from individual averages.

## Connection and credentials

Users connect their own account through **Profil → Mine TrackMan-data → Koble
til TrackMan**, then sign in at TrackMan and approve the displayed code. The
signed-in user's Sportsmodus pages show a compact connection notice until that
user has stored credentials. The notice links to `/me/trackman/#trackman-connection`;
the connection page itself uses its existing connection panel. Anonymous and
tour-only users do not see the notice. The shared template context queries only
the current user's account ID with nonempty credentials; it exposes a boolean,
not credentials, and never makes upstream requests. Sync errors alone do not mean
the user has disconnected, so they do not trigger a misleading login notice.

`/me/trackman/` starts TrackMan's device authorization. The user logs in only at
`https://login.trackmangolf.com/device`. OAuth device/access/refresh credentials
are encrypted with `services.secret_store`; they never enter browser cookies,
exports, process arguments or operational logs. Session-bound CSRF tokens protect
all connection/sync/disconnection actions. A previously bound player ID cannot
be replaced by a different account. Disconnection removes credentials and keeps
the historical archive. Account locks serialize polling, refresh and archive jobs
across Flask workers/cron. Disconnect while a sync holds the lock is rejected.

The client currently uses the public TrackMan Golf native client ID documented
by [apiman](https://github.com/l3wi/apiman), with device and refresh grants from
TrackMan's OpenID discovery. `TRACKMAN_CLIENT_ID` can override it. This is an
unofficial integration, not an officially registered Shanklife OAuth application.
There is no TrackMan client secret and no stored TrackMan password. The upstream
may change the client or API; the connection page reports failure without wiping
history. Protect the application's `SECRET_KEY`/`SHANKLIFE_CREDENTIAL_KEY` and
back up the database together with the server's private key configuration.

## Archive and coverage

Tables registered in `services/trackman_models.py` are created by normal
`db.create_all()`; no existing golf tables or scores are rewritten.

- `trackman_accounts`: encrypted OAuth state and bound TrackMan player ID.
- `trackman_archives`: unique user/category/remote ID, type and fetch time.
  Complete reads retain original JSON. On partial GraphQL errors the canonical
  record preserves previously known values. Since 2.1.10, `partial_responses`
  contains bounded diagnostic metadata, not an accumulating full-body history.
  Usable golf data from failed reads is deduplicated in `recovered_golf`.
  No missing/null field or truncated list from an errored read erases known data.
  The current GraphQL schema is also archived.
- `trackman_sync_runs`: source counts, API-reported totals, gaps, errors,
  schema checksum and completion status. Failed runs preserve prior records.
- `trackman_rounds`: own-user projection, environment, completion and hole data.

`services/trackman_api.py` discovers the current GraphQL schema, reads only `me`
and nodes discovered from those private sources, includes hidden activities,
follows offset pages and checks counts/repeated pages. Scalar fields, actual and
normalized measurements, trajectories, scorecard holes/shots/statistics, game
settings, equipment and handicap history are included. It avoids other players'
scorecards/global discovery and treats facilities, courses and tournament graphs
as context references. The native schema can expose fields that this account
cannot read; partial GraphQL responses are retained and every reported field
error is included in coverage. Some `data` objects expose **keys only**; their
values are inaccessible through this schema. Fields with required arguments,
reference/depth boundaries, inaccessible data and unresolved nested pagination
are listed, never described as a complete import. Query size is capped before
HTTP; contextual graphs must not be expanded into unbounded queries.

Media/report URLs and metadata are preserved. Binary video/PDF payloads are not
mirrored and signed links can expire. A JSON export contains raw golf records,
schema and coverage, but no OAuth credentials. Every browser/detail/export/query
is scoped to the current user's ID. Other-player scorecard references are also
stripped before storage/administrative import and before preserving older partial
snapshots; those fields are excluded from upstream selections. This applies when selecting another player's
public outdoor statistics.

## Statistics rules

The source selector applies to `/stats/`, `/stats/ai`, `/me/rounds` and the native
API `/api/v1/shanklife/stats?environment=all|simulator|outdoor`.
Sample counts/numerators are pooled; rounded percentages are never averaged.
Full round records require 9/18 expected, played and scored holes and matching
gross total. Partial rounds supply only played holes and are excluded from best
round/average round summaries. Zero/unplayed holes stay in the raw archive.
TrackMan's hole `putts` includes the final conceded stroke when
`gimmeWasGiven=true`. Manual-putting averages include the whole hole, including
that gimme; never add another stroke or discard the preceding played putts.
`played_putts_total` subtracts one gimme from each known manual hole's recorded
count, `gimmes_total` counts explicit concessions, and `automatic_putts_total`
counts known automatically assigned putts separately. Auto/unknown putting modes
are excluded from both manual averages. `putts_total`/`putting_holes` and
`played_putts_total`/`played_putting_holes` expose independent denominators;
missing putts or a missing concession flag cannot establish a played-putt count.
Known zero is retained, absent samples yield null, and contradictory negative or
nonintegral counts stay out of derived statistics. Gimme totals include only
explicit TrackMan flags; outdoor entries do not have a concession field.
UI, round summaries, native API and AI share the same functions. Existing
projections already contain original hole counts/flags, so the fix takes effect
without a new upstream sync, schema migration or historical database rewrite.
The original archive is unchanged. Unsupported green
miss, bunker, fairway-per-club and putt-distance comparisons retain outdoor samples
only, rather than inventing simulator measurements. Detailed fairway outcomes
and per-club fairway percentages explicitly use outdoor samples. Club and distance
averages pool available first-tee-shot data, preferring ScorecardShot.total (played
simulator distance) over launch measurement.total; unknown clubs are retained.
Completed rounds without known par retain gross records but no to-par value.
AI player/course/hole totals pool eligible own simulator rows and exclude team/match.
Practice strokes never count
as completed rounds. There is no GolfBox submission/edit route for imported data.
An outdoor round uploaded from another service is not automatically merged with
an existing manual record: identity is independent of environment/source.

## Runtime and development

`python scripts/sync_trackman.py [--user-id N]` runs a full history reconciliation
for connected users. Production cron `/etc/cron.d/shanklife-isolated-jobs`
starts `shanklife-trackman-cron.service` at 00:17, 06:17, 12:17 and 18:17
(Europe/Oslo). The isolated service runs as `sl-pro` with its pre-provisioned
`/opt/shanklife/venvs/shanklife_pro-20261022` runtime, private environment files,
and existing filesystem restrictions. Do not reinstall the legacy user crontab
or recreate the old `/tmp` runtime. Its timeout override is in
`deploy/shanklife-trackman-cron.override.conf`; a full reconciliation of multiple
accounts may exceed the former 600-second limit. The one-hour cap remains below
the six-hour schedule interval. Both global security and app maintenance guards
must remain in place. Logs show counts/status only. UI sync jobs run in a daemon thread, so a process restart interrupts them;
the next full sync safely upserts the same remote IDs. Each index/record/projection
write is committed before the next network request, so full-history retrieval
does not hold a SQLite writer lock while waiting for TrackMan. No archive records are
silently removed when TrackMan hides/deletes a source or a request fails.

Use a fresh Python 3.11 virtualenv with `pip install -r requirements.txt pytest`,
a private temporary SQLite database, and the app directory name `shanklife_pro`.
Run `SECURITY_SESSION_SECRET=synthetic-local-test-secret SHANKLIFE_MAIL_DISABLED=1
python -m pytest -q` (environment assignments and command on one shell line),
which loads `pytest.ini`'s shared-security fixture plugin. Never run development
against `/Volumes/Shared` or the production database.
Read-only live verification uses SQLite URI `mode=ro`/`PRAGMA query_only=ON`.
The independently requested tester must check data isolation, source filters,
missing/zero/partial/putting rules, pagination, retries, refresh, export and mobile
layout. Desktop/iPhone browser emulation is not a physical iPhone test.

Production deployment enables maintenance before modifying production source
and uses the exact committed version. Code-only releases retain source rollback;
schema migrations or bulk data rewrites require one verified database backup. The nginx maintenance setup
makes the static page available through app restarts; nginx configs are backed
up before edits and validated before reload. `SHANKLIFE_GIT_SOURCE` may point to a
Git bundle created from named `main` for Pi fetch when HTTPS auth is unavailable.

For an already approved local archive, administrators may use
`python scripts/import_trackman_archive.py --username <exact-user>` with private
JSON on standard input. It verifies the token's player ID against the archive
and the existing binding, encrypts credentials with the target server's key and
upserts records for that user only. Never commit or log the transfer payload.

## Partial GraphQL responses (2.1.6)

A failed non-null handicap field (observed at
`me.hcp.currentRecord.adjustmentBasedOn`) can null the entire `me` parent.
Root, node and nested-page reads validate parents before indexing them. Such a
source is reported failed/partial. Originally the exact response was retained;
2.1.10 replaces full diagnostic bodies with bounded metadata and recovered golf
observations (see TRACKMAN_STORAGE.md). Its good historical canonical data is
preserved. Other roots, including activities and scorecards, continue. Missing
pages or error-null sources must never be treated as successfully empty.

This release changes code only, with no schema migration or bulk rewrite; use
`SHANKLIFE_DATABASE_CHANGES=0`. Routine archive upserts during a normal sync do
not change that classification. Keep a verified source rollback and retain
service UID/ACL restrictions. The legacy deploy script predates isolated systemd
jobs: use a reviewed manifest deployment for this release, do not reinstall its
old cron/runtime configuration.

For local regression tests use a fresh Python 3.11 environment and pytest with
the existing `pytest.ini` security fixture plugin. Keep the clone directory name
`shanklife_pro` beneath a unique temporary parent so that the shared-auth fixture
uses this app's user scope. A bare unittest run does not load the plugin; do not
disable production security to compensate.

Isolated deployment maintenance uses two per-app markers: the app-local
`instance/maintenance.lock` and `/run/shanklife-pro-maintenance.lock` for nginx.
`www-data` must be able to stat the nginx marker without entering private runtime
directories. Install/migrate the guards with
`sudo python3 scripts/install_maintenance_proxy.py --app-dir /home/kristian/shanklife_pro --port 5055 --maintenance-file /run/shanklife-pro-maintenance.lock`.
Create both per-app markers before source changes, require both public hosts to
serve static HTTP 503, and retain them through restart. The app also checks its
local marker even when its configured maintenance path is the global security
marker. Remove only the per-app deployment markers after runtime verification;
never create/remove `/etc/shanklife/webapps-maintenance` as an incidental app
deploy action. Back up both nginx vhosts before changing either.

## Swing explorer

The owner-scoped advanced round/shot explorer, metric definitions, original units,
physical-event classification, local CSV and validation/release workflow are
documented in [TRACKMAN_SWING.md](TRACKMAN_SWING.md).

## Bounded storage and offline cleanup (2.1.10)

See [TRACKMAN_STORAGE.md](TRACKMAN_STORAGE.md) for diagnostic retention,
revision checks, golf-preserving compaction, backup, maintenance and validation.

### Kvarterssjekk fra 2.1.14

På Pi kjører shanklife-scorecards.timer ved minutt 12, 27, 42 og 57. Installer begge deploy/shanklife-scorecards.* i /etc/systemd/system, kjør systemctl daemon-reload og enable --now på timeren. Kontroller med systemctl list-timers og journalctl -u shanklife-scorecards.service. For retur, disable --now på timeren før forrige kodeversjon startes. Ingen tabellendringer. Bruker eksisterende isolert Python-miljø og kontolås. scripts/sync_trackman.py --rounds leser bare scorekort for tilkoblede, tidligere bekreftede kontoer, hopper over uendrede revisjoner og lar dekningsrapporten fra full synk stå. Hele historikken går fortsatt kl. 00.17, 06.17, 12.17 og 18.17. Runder kan først vises når TrackMan gjør dem tilgjengelige. Spillerlisten i /api/v1/coach/players avgrenser til Pro-tilganger og gir kun visningsnavn, stabil UUID og egenmarkering. Ingen TrackMan-data deles med Svinglinje.
