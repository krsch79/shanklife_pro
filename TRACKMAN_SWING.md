# TrackMan swing explorer

## Purpose and entry points

`/me/trackman/swing` explores the signed-in user's archived CoursePlay rounds.
Links are provided under Insights, the TrackMan archive and each round/scorecard
hole. A `round_id` or `hole` query parameter opens a focused view. It works with
retained archives even after disconnecting TrackMan. It never initiates a sync.

The page offers club/round/date/hole/lie/environment/event filters, user-selected
scatter axes and presets, per-round trends, weighted per-shot comparisons,
searchable definitions/coverage, column selection, sorting/pagination, full
individual event inspection and local CSV download. Speed defaults to **mph**;
km/h is selectable. Distances can be metres or yards.
Club selectors and comparisons use conventional bag order: driver, numbered
woods, hybrids, irons, wedges and putter. Numbered clubs sort numerically; named
wedges have conventional positions, without claiming measured loft or distance.
Unrecognised club codes remain visible after the recognised families.

A selected round shows matched events and distinct matched holes against all
recorded hole metadata, plus a hole-by-hole view with nullable par, first
recorded physical club for the whole hole, and current-filter event counts.
Original course hole numbers are retained in shot tables and CSV, separately
from shot count. First recorded club is not inferred from par/distance and is
not claimed to be a tee shot if earlier data is missing. Gimme/AutoPutt/Drop never
become a first physical club. Round and playoff phases remain separate; missing
hole numbers are reported rather than silently assigned. Par is context, not a
new swing measurement. This is read-only, without archive/projection rewrites.

## Source, ownership and read boundaries

`services/trackman_swing.py` joins canonical `trackman_archives` scorecards to
`trackman_rounds` on **both user ID and remote ID**. Only the current user's
CoursePlay records enter the explorer. Neither accounts/credentials nor other
users' archives are queried. Practice/small-game cards are not golf rounds.
All GET, data and detail routes require the existing shared login and app grant;
foreign rounds/events return 404. The TrackMan blueprint supplies
`Cache-Control: private, no-store`. No private JSON enters the service-worker
cache, persistent browser storage or server-wide caches. All source data is
read-only, with no migrations, new tables or archive/projection rewrites.

- `/me/trackman/swing/data`: readable owner-scoped records; optional `round_id`.
- `?compact=1`: the same records with repeated field names dictionary-encoded
  as `columns-v1`. The browser expands these without rounding or imputing nulls.
- `/me/trackman/swing/shot/<round_id>/<key>`: lazy original populated event
  fields, including long arrays, scoped again to the owning user and round.
  Event keys include the raw event's position/ID, so obsolete keys return 404.

Large arrays are counted rather than sent for every shot. The individual detail
GET retains their complete values. Other-player scorecard references are stripped
recursively, including on detail reads. Unknown populated scalar measurement
fields are discovered dynamically and exposed as **raw values with unknown
units**, not assigned a guessed unit or physiological interpretation. Boolean,
text, position and timing context stays inspectable without being averaged as
swing measurements. Zero and false are real values, distinct from absent/null.

## What is a swing sample?

A `ScorecardShot` is not always a physical swing. Actual archived `shotResult`
values include `NormalShot`, `HoleOut`, `Rehit`, `Gimme`, `AutoPutt` and `Drop`.
Assigned events can themselves contain non-null speeds and other measurements. The Gimme label can also be attached to the preceding physical swing; the score context must disambiguate it.

NormalShot, HoleOut and Rehit are eligible for swing statistics. A Gimme-tagged preceding swing is also eligible only when confirmed by the hole score context described below. Omslag
(Rehit) can be excluded explicitly. Assigned Gimme/AutoPutt/Drop/unknown event types remain
inspectable via All recorded events, but never enter scatter plots, trends or
averages. A physical event missing a particular measurement counts as an event,
not as a zero-valued measurement. Putter swings can be selected separately; these
are recorded putter events, not the scorecard's putt/gimme totals.

Team and unknown team-status rounds are excluded from the initial individual
selection. Explicit team/all selections are labelled as recorded team/unknown
data, not claimed to be the current person's individual swings. Unknown bay
kinds are labelled unknown, never assumed outdoor. Partially played rounds,
recorded shots on unfinished holes and playoff shots stay available. Repeated
nonempty event IDs within a round are counted once; missing IDs never collapse
independent swings. Omitted duplicate count is included in dataset totals.

## Metric semantics and units

The metric registry is in `services/trackman_swing.py`. Labels/descriptions are
short Norwegian explanations of TrackMan's own parameter definitions; it contains
no benchmarks or automated coaching claims. Every metric keeps its source key,
original unit and definition link. Distinct sources are never silently merged:

- `shot.total` is the distance on the scorecard event itself.
- `measurement.total`, `measurement.totalActual`, `carry`, `carryActual`, side
  and curve variants are separate fields. Carry in the main definition refers
  to landing at launch elevation; actual variants retain separate identities.
- A `normalizedMeasurement` object, if returned, has its own prefixed metrics.
  The current flat `measurement` object is **not labelled normalized** merely
  because the portal sometimes displays normalized distances.

The account's speed fields are m/s (confirmed during account mapping and by the
user). Conversion at display/export only: mph = m/s × 3600/1609.344; km/h = m/s ×
3.6. Distances use metres; yards = m/0.9144. Face-impact offsets are stored in m
and displayed in mm; low-point offsets use cm. Angles remain degrees, spin rpm,
flight times seconds, and smash factor dimensionless. Units not verified for a
field remain unknown/raw. Original event detail retains original units.

Signed angles/offsets retain TrackMan's signs. No handedness is guessed; no
left/right-handed draw/fade or open/closed diagnostic is inferred from a sign.
Simulator world/image coordinates are context, not pooled landing dispersion or
personal GPS tracks. Scatter dispersion uses the actual chosen measurement axes.

Each mean/median/std/min/max uses only finite numeric values of that exact field.
Numeric strings, booleans and nonfinite values are not numerical samples. All
rounds are pooled **per shot**, never by averaging round averages. Population
standard deviation describes the observed spread, not a confidence interval.
Trend points each show a round's mean and one standard deviation. Correlations
use only paired available fields, require at least three observations and
nonzero variance, and imply no causation. No outliers are silently removed.

CSV includes the filtered event selection, all discovered metrics in selected
presentation units, event eligibility and context. It uses UTF-8 BOM, semicolons
and decimal commas for Norwegian spreadsheet import. Strings that could be
spreadsheet formulae are quoted/escaped with a safe leading apostrophe; numeric
negatives stay numeric. Long arrays are available through original event/archive
reads. Downloads are generated locally, without upload or external telemetry.

## Primary references, checked 2026-11-30

- [TrackMan parameter definitions](https://support.trackmangolf.com/hc/en-us/articles/5089892383515-Practice-Trackman-Data-Parameter-Definitions)
- [Carry and launch elevation](https://support.trackmangolf.com/hc/en-us/articles/39726543090971-Parameters-Carry-Tee-to-Green)
- [Club speed](https://support.trackmangolf.com/hc/en-us/articles/39724348308891-Parameters-Club-Speed-Tee-to-Green)
- [Spin rate](https://support.trackmangolf.com/hc/en-us/articles/39726491252251-Parameters-Spin-Rate-Tee-to-Green)
- [Face to path](https://support.trackmangolf.com/hc/en-us/articles/39724525751707-Parameters-Face-to-Path-Tee-to-Green)
- [Impact height](https://support.trackmangolf.com/hc/en-us/articles/39724519074843-Parameters-Impact-Height-Tee-to-Green)
- [Low point](https://support.trackmangolf.com/hc/en-us/articles/39724600685339-Parameters-Low-Point-Distance-Tee-to-Green)
- [Spin axis](https://support.trackmangolf.com/hc/en-us/articles/39726408967323-Parameters-Spin-Axis-Tee-to-Green)
- [D-plane tilt](https://support.trackmangolf.com/hc/en-us/articles/39726207070875-Parameters-D-Plane-Tilt-Tee-to-Green)
- [Portal normalization differs from raw measurements](https://support.trackmangolf.com/hc/en-us/articles/29414570963868-Portal-Player-How-to-De-Normalise-Dynamic-Reports)

The live authenticated `ShotMeasurement` schema was also inspected read-only.
Its generic impact-height description conflicts with the specialist help page;
the specialist face-centre definition above is used. Missing schema values are
not manufactured, and the raw source keys remain visible for audit.

## Validation and release

Use a fresh Python 3.11 environment, pytest and the existing security fixture
plugin (see TRACKMAN.md). Run the full Python suite and
`node tests/trackman_swing_math.mjs` using the configured bundled Node runtime.
Boundary tests cover ownership, empty/partial data, assigned-event exclusion,
source identity, zero/false/nonfinite values, lazy arrays, compact transport,
no data writes and exact versioned transitive service-worker assets.

Browser QA must exercise desktop and iPhone portrait/landscape, filtering,
round/hole deep links, speed/distance switching, sorting/pagination, empty
results, detail/modal, field dictionary, CSV and both account sessions. Use an
isolated local fixture with no real credentials; never put its golf data,
sessions or database in Git. Reload/restart after template edits before QA.
Browser emulation does not prove physical iPhone/native WebView behaviour.

Code-only release: no database backup/migration. Retain a source rollback, use
both per-app maintenance markers from TRACKMAN.md, keep existing service isolation,
verify user-file read ACLs, health and exact committed production blobs, push the
release and verify the deployment email. Do not run the legacy /tmp-runtime deploy
flow or alter the global security-maintenance marker.

## Complete round list (2.1.13)

`/me/trackman/round/<round_id>/shots` renders every dictionary observation in
main-hole and playoff shot arrays, in source order. From2.1.16 it groups these by hole and adds explicit concession rows using round_shot_view. It uses the same owner and
remote-ID join as swing data but deliberately skips all analysis filters,
pagination and ID deduplication. Empty measurement objects do not hide shots.
Assigned events retain their labels and never become physical swings. The list
count is an observation count, not the round score. Repeated references remain
inspectable here while statistical samples continue to deduplicate IDs.

Each link uses a clean swing URL with `round_id`, `shot=<opaque key>`, all clubs,
all events and all scopes. Initial shot opening resolves against the whole data
set, regardless of active filters; duplicate references fall back to the
owner-scoped lazy detail endpoint. That endpoint includes event metadata and
localized definitions so even unique fields on repeated references can be read.
Closing the dialog removes the shot parameter. Obsolete keys show an explicit
message. Both round scorecard and selected-round swing view link to the list.

Verified production example before the fix: St Andrews Old Course, 28 November
2026, round 197, hole 17 is par 4. Shot 3 is 52Wedge, HoleOut, 14.0043759m,
Rough to HoleCup, and is already present as a physical event with populated
measurements. A regulation-approach filter selects shot 2 on that hole, not
shot 3. No re-sync or data rewrite is needed. This is a code-only release
(SHANKLIFE_DATABASE_CHANGES=0), using the existing isolated Gunicorn runtime.

## Hole scores, concessions and distance (2.1.16)

The round list groups all source observations by main/playoff hole, shows the
recorded grossScore and par per hole, and totals scored main holes separately
from playoff holes. Counts of observations are not used as the score.

Verified round220 hole1: par5, grossScore5, four source shots. Shot4 is a
17.9000575m wedge ending1.6119307m from the pin with shotResult=Gimme. The
concession is attached to the preceding swing, not a separate source record.
The view retains shot4 and adds a separate numbered5 concession row from the
explicit hole.gimmeWasGiven flag. This row has no measured stroke length,
launch measurements, detail key or fake GPS. Its distance0 is labelled as
conceded in hole, not a measured ball position.

services/trackman_scoring.py recognises a physical Gimme-tagged preceding shot
only when the unedited played-hole score, explicit concession flag, last shot
number=score-1, finalLie=Green and positive finite played distance agree.
Measurement presence alone still never establishes a physical swing. Assigned
Gimme/AutoPutt/Drop/unknown events stay excluded. Existing separate Gimme
records are not duplicated. Ambiguous numbering is shown as unknown, not
invented; grossScore remains authoritative. This fixes swing eligibility and
derived proximity for context-confirmed preceding shots without admitting
synthetic concessions into statistical samples. Original raw result is kept.

Distance after each source observation uses horizontal finite x/z positions
relative to the hole pin, in metres. Missing coordinates remain missing. The
view does not rewrite archive/projections, preferences or putting totals.
Release is code-only (SHANKLIFE_DATABASE_CHANGES=0); keep isolated runtime,
current sync timers and grants unchanged. Browser QA includes visible hole
scores, a separate fifth-stroke concession, distance1.61m vs conceded0m,
shot4 details, mobile cards, all source links and cross-owner denial.

## Inline shot previews and hole length (2.1.17)

Each row has a native HTML details/summary disclosure below it. It opens the
populated central measurement fields without navigation, requests, persistent
browser storage or a second copy in the database. Numbered links and the link
inside each disclosure retain access to all original shot data and the map.
Concessions/assigned events have an explicit no-measured-swing-data message.

shot_preview uses the existing localized metric registry for labels/definitions.
It exposes only finite numeric values, preserving zero and signed angles.
Played shot.total and launch measurement.total remain distinct; normalized
measurements have their own prefixed labels. Missing fields are omitted, not
filled with zero. Unsupported/other fields remain available in full detail.
Speeds are converted from m/s to mph by default; the page selector switches
all preview speed values to km/h using their original numeric data attribute.
The standalone versioned script has no imports and never fetches private data.
The public service-worker cache contains that exact versioned script URL.

Hole headings show the archived hole.distance in metres, not shot carry or the
straight-line pin proximity. Round220 hole1 confirms 560m (Gold tee), compared
with the different pin-position distance. Missing/invalid lengths remain unknown.
The view is read-only; this release uses SHANKLIFE_DATABASE_CHANGES=0 and the
existing isolated runtime and quarter-hour scorecard timer.
