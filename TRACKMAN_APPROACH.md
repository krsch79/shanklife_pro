# TrackMan proximity, terminology and shot maps (2.1.11)

## Calculated distances

`services/trackman_geometry.py` calculates horizontal distance in meters as
`hypot(ball.x - pin.x, ball.z - pin.z)`. The archived Position x/z fields are
world coordinates; y is elevation. These are not image pixels or GPS degrees.
The meter scale was independently checked against two recorded pin UTM positions
in round197, yielding349.534780meters in both representations.

The read model adds `derived.distanceToPinBefore` and `derived.distanceToPinAfter`
for recorded physical NormalShot/HoleOut/Rehit events. Original measurement,
normalizedMeasurement and scorecard shot.total fields remain separate and intact.
No archive/projection is rewritten or permanently cached to add these metrics.
Zero is valid only when the coordinates yield zero. Missing/non-finite positions
remain missing; a missing distance never becomes zero.

`derived.regulationProximity` applies only to recorded shotNumber1on par3,
2on par4and3on par5. Missing par, unplayed holes, unknown clubs, putters, shots
starting on Green/HoleCup, Gimme/AutoPutt/Drop/unknown events are excluded.
Rehits follow the existing visible filter. Missed greens remain in the sample.
The green-hit rate describes this selected approach population, not official GIR:
a player already on the green before the par-2slot has no approach in that slot.
Team/unknown ownership and indoor/outdoor filters retain their existing behavior.
Main and playoff holes remain separately identified.

The page has an approach summary with sample/missing counts, mean, median,
green-hit coverage and distance thresholds. Derived metrics also work in chart
selectors, grouping, the shot table and CSV. Existing mph/default SI storage and
yard/meter conversions remain unchanged.

## Per-user field language

`trackman_preferences(user_id PRIMARY KEY, field_language CHECK en/nb DEFAULT en)`
is app-owned and additive. The shared users/authentication schema is unchanged.
A missing preference row means English, for existing and new users alike; there
is no bulk rewrite or cookie/localStorage-based language default.

POST `/me/trackman/preferences` requires both the shared CSRF token and TrackMan
CSRF token. It always upserts the authenticated owner; request user IDs cannot
select another owner. The selector shows saving/error state and reloads field
metadata while retaining filters. Labels, definitions, groups, club presentation,
event descriptions, unit notation and CSV headings follow the preference.
Original API field identifiers and archived values are never translated.

`services/trackman_language.py` uses TrackMan English terminology and explicit,
unambiguous shortened labels. Unknown definitions/units remain marked unverified.
Sources: https://support.trackmangolf.com/hc/en-us/articles/5089892383515-Practice-Trackman-Data-Parameter-Definitions
and parameter-specific links in services/trackman_swing.py.

## Keyless map in the shot dialog

The user selected OpenStreetMap instead of a Google Maps API key. Leaflet1.9.4
is vendored locally with its upstream BSD license. The owner-scoped shot endpoint
returns only validated start/end/pin latitude/longitude in a separate geometry
object; these are the recorded geographic coordinates, not a guessed projection.

The map shows three labeled points, a start-to-end line for physical shots, and
a dashed end-to-pin line. It represents recorded endpoints, not a measured 3D
flight curve or a road route. Nonphysical events are labeled and have no physical
shot line. Missing positions, tile errors and detail-request errors are handled
without inventing a location. Closing/changing a shot disposes the previous map;
stale asynchronous reads cannot draw the previous shot into the current dialog.

The default browser tile URL is https://tile.openstreetmap.org/{z}/{x}/{y}.png.
`TRACKMAN_MAP_TILE_URL` can replace the tile endpoint operationally; retain the
proper attribution for any replacement service. Browser cache headers and
strict-origin-when-cross-origin Referer are preserved. Tiles are loaded only for
an opened dialog, and no prefetch, server mirroring or service-worker tile cache
is used. Upstream policy: https://operations.osmfoundation.org/policies/tiles/.

## Schema release and tests

This additive table is a schema change: use SHANKLIFE_DATABASE_CHANGES=1 and take
one verified consistent full backup. Under both per-app maintenance flags, stop
shared DB writers (including balletour-survey), update committed source preserving
ACLs, then run the following once with the configured database path before
starting multiple Gunicorn workers:

```
python scripts/migrate_trackman_preferences.py --database /configured/path/to/shanklife_pro.db
```

The script uses BEGIN IMMEDIATE and mode=rw, requires the users schema, and never
rewrites users, archives, golf projections or passwords. Old source can ignore
the additive table on rollback; do not restore a whole DB over resumed user writes.
Keep the existing isolated sl-pro/Gunicorn runtime and private environment files.

Run pytest with pytest.ini's security_test_support plugin, including
`tests/test_trackman_approach.py`, and node tests/trackman_swing_math.mjs.
Tests cover independent3/4/5geometry, zero/missing/invalid values, all par slots,
putting/concession exclusion, all English definitions, preference owner/CSRF
boundaries, immutable golf reads, map ownership and two concurrent migration
processes. Browser QA must cover both languages across reload/users, an approach
miss outside the green, CSV, units, visible real tiles/attribution, switching
shots, missing GPS, tile failure and phone/desktop layout.
