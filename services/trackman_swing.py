"""Owner-scoped, read-only swing exploration over canonical CoursePlay cards.

No sync, schema changes, credential reads, persistent caches or private API calls.
Measurements stay in their original units; presentation converts at the edge.
"""
import hashlib
import json
import math
from collections import Counter

from sqlalchemy import and_

from extensions import db
from services.trackman_api import own_record
from services.trackman_models import TrackManArchive, TrackManRound
from services.trackman_geometry import shot_geometry, map_geometry, green_hit
from services.trackman_language import localize_metric, localize_context, EVENTS
from services.trackman_scoring import is_physical_shot, gimme_follows_shot, missing_gimme, stroke_number

DEFINITIONS = 'https://support.trackmangolf.com/hc/en-us/articles/5089892383515-Practice-Trackman-Data-Parameter-Definitions'
SOURCES = {
    'carry': 'https://support.trackmangolf.com/hc/en-us/articles/39726543090971-Parameters-Carry-Tee-to-Green',
    'impactHeight': 'https://support.trackmangolf.com/hc/en-us/articles/39724519074843-Parameters-Impact-Height-Tee-to-Green',
    'lowPointDistance': 'https://support.trackmangolf.com/hc/en-us/articles/39724600685339-Parameters-Low-Point-Distance-Tee-to-Green',
    'faceToPath': 'https://support.trackmangolf.com/hc/en-us/articles/39724525751707-Parameters-Face-to-Path-Tee-to-Green',
    'spinAxis': 'https://support.trackmangolf.com/hc/en-us/articles/39726408967323-Parameters-Spin-Axis-Tee-to-Green',
    'dPlaneTilt': 'https://support.trackmangolf.com/hc/en-us/articles/39726207070875-Parameters-D-Plane-Tilt-Tee-to-Green',
    'clubSpeed': 'https://support.trackmangolf.com/hc/en-us/articles/39724348308891-Parameters-Club-Speed-Tee-to-Green',
    'spinRate': 'https://support.trackmangolf.com/hc/en-us/articles/39726491252251-Parameters-Spin-Rate-Tee-to-Green',
}
# Raw SI distances/speeds; angles are degrees, spin rpm. Unknown fields never
# inherit a guessed unit just because their name resembles another parameter.
METRICS = {
    'ballSpeed': ('Ballhastighet', 'Ball', 'speed', 'Farten til ballen rett etter treffet.'),
    'clubSpeed': ('Køllehastighet', 'Kølle', 'speed', 'Køllehodets fart like før balltreffet.'),
    'smashFactor': ('Smash factor', 'Ball', 'ratio', 'Ballhastighet delt på køllehastighet.'),
    'attackAngle': ('Angrepsvinkel', 'Kølle', 'angle', 'Køllehodets vertikale bevegelsesretning gjennom treffet.'),
    'clubPath': ('Køllebane', 'Kølle', 'angle', 'Køllens bevegelsesretning relativt til mållinjen.'),
    'faceAngle': ('Bladvinkel', 'Kølle', 'angle', 'Køllebladets retning relativt til mållinjen.'),
    'faceToPath': ('Face to path', 'Kølle', 'angle', 'Bladvinkel relativt til køllebanen, ikke mållinjen.'),
    'dynamicLoft': ('Dynamisk loft', 'Kølle', 'angle', 'Køllebladets vertikale vinkel ved treffet.'),
    'dynamicLie': ('Dynamisk lie', 'Kølle', 'angle', 'Skaftets vinkel mot underlaget ved treffet.'),
    'spinLoft': ('Spinnloft', 'Kølle', 'angle', 'Vinkelen mellom køllens bevegelse og bladretningen.'),
    'spinRate': ('Spinnrate', 'Ball', 'spin', 'Ballens omdreininger per minutt etter treffet.'),
    'spinAxis': ('Spinnakse', 'Ball', 'angle', 'Helningen på ballens rotasjonsakse.'),
    'spinAxisActual': ('Spinnakse · actual', 'Ball', 'angle', 'TrackMans actual-variant av spinnaksen.'),
    'dPlaneTilt': ('D-plane-helning', 'Sving', 'angle', 'Forventet spinnakse fra kølleleveransen, uten gear-effekt.'),
    'launchAngle': ('Utgangsvinkel', 'Ball', 'angle', 'Ballens vertikale retning når den forlater køllen.'),
    'launchDirection': ('Utgangsretning', 'Ball', 'angle', 'Ballens horisontale startretning mot mållinjen.'),
    'carry': ('Carry · lik høyde', 'Ballflukt', 'distance', 'Luftlengde til banen igjen når utslagets høyde.'),
    'carryActual': ('Carry · faktisk', 'Ballflukt', 'distance', 'TrackMans actual-verdi for faktisk landing; holdes separat fra carry på lik høyde.'),
    'total': ('Total · målefelt', 'Ballflukt', 'distance', 'TrackMans totalfelt, inkludert beregnet rull.'),
    'totalActual': ('Total · actual', 'Ballflukt', 'distance', 'Actual-varianten av total lengde, separat fra simulatorens spilte lengde.'),
    'carrySide': ('Sideavvik · carry', 'Ballflukt', 'distance', 'Sideavstand fra mållinjen ved carry på lik høyde.'),
    'carrySideActual': ('Sideavvik · faktisk carry', 'Ballflukt', 'distance', 'Actual-varianten av sideavvik ved landing.'),
    'side': ('Side · målefelt', 'Ballflukt', 'distance', 'TrackMans separate sidefelt; ikke slått sammen med carry side.'),
    'totalSide': ('Sideavvik · total', 'Ballflukt', 'distance', 'Sideavstand fra mållinjen ved beregnet sluttposisjon.'),
    'totalSideActual': ('Sideavvik · total actual', 'Ballflukt', 'distance', 'Actual-varianten av sideavvik ved sluttposisjon.'),
    'curve': ('Kurve', 'Ballflukt', 'distance', 'Sidebevegelsen fra startretningen frem til carry.'),
    'curveActual': ('Kurve · actual', 'Ballflukt', 'distance', 'Actual-varianten av kurven i ballbanen.'),
    'maxHeight': ('Maksimal høyde', 'Ballflukt', 'distance', 'Ballbanens høyeste punkt over utslagshøyden.'),
    'hangTime': ('Flytid', 'Ballflukt', 'time', 'Tid til carry på lik høyde.'),
    'landingAngle': ('Landingsvinkel · lik høyde', 'Ballflukt', 'angle', 'Ballbanens vinkel ved landing på utslagets høyde.'),
    'landingAngleActual': ('Landingsvinkel · faktisk', 'Ballflukt', 'angle', 'Actual-varianten av landingsvinkelen.'),
    'lastData': ('Siste registrerte ballpunkt', 'Ballflukt', 'distance', 'Avstanden til siste registrerte punkt i ballflukten.'),
    'impactHeight': ('Treffhøyde', 'Treffpunkt', 'mm', 'Treffpunktets høyde relativt til sentrum av kølleflaten.'),
    'impactOffset': ('Treffavvik sideveis', 'Treffpunkt', 'mm', 'Treffpunktets sideavstand fra sentrum av kølleflaten.'),
    'lowPointDistance': ('Lavpunkt · lengde', 'Sving', 'cm', 'Avstand til svingbuens laveste punkt.'),
    'lowPointHeight': ('Lavpunkt · høyde', 'Sving', 'cm', 'Lavpunktets vertikale avvik fra kølleposisjonen ved treff.'),
    'lowPointSide': ('Lavpunkt · side', 'Sving', 'cm', 'Lavpunktets sideavvik målt på tvers av mållinjen.'),
    'swingDirection': ('Svingretning', 'Sving', 'angle', 'Svingplanets retning relativt til mållinjen.'),
    'swingPlane': ('Svingplan', 'Sving', 'angle', 'Svingplanets vertikale vinkel mot horisonten.'),
    'swingRadius': ('Svingradius', 'Sving', 'distance', 'Radiusen til køllens svingbue.'),
    'distanceFromPin': ('Til pinnen · landing', 'Ballflukt', 'distance', 'Avstand fra landingspunktet til pinnen.'),
    'distanceFromPinTotal': ('Til pinnen · slutt', 'Ballflukt', 'distance', 'Avstand fra sluttposisjonen til pinnen.'),
    'targetDistance': ('Avstand til valgt mål', 'Ballflukt', 'distance', 'Avstand fra utslagsstedet til valgt mål.'),
    'backswingTime': ('Baksvingstid', 'Putting', 'time', 'Varighet av baksving i TrackMan-feltet.'),
    'forwardswingTime': ('Framsvingstid', 'Putting', 'time', 'Varighet av framsving i TrackMan-feltet.'),
    'tempo': ('Tempo', 'Putting', 'ratio', 'Forholdet mellom baksvingstid og framsvingstid.'),
    'strokeLength': ('Slaglengde · putterbevegelse', 'Putting', 'distance', 'Lengden på putterens bevegelse i baksvingen.'),
    'rollSpeed': ('Rullehastighet', 'Putting', 'speed', 'Ballens hastighet i rullefasen.'),
    'skidDistance': ('Sklilengde', 'Putting', 'distance', 'Lengden ballen sklir før den ruller.'),
    'entrySpeedDistance': ('Avstand ved entry speed', 'Putting', 'distance', 'Avstand til punktet med TrackMans entry speed.'),
    'break': ('Break', 'Putting', 'distance', 'Ballens sidebevegelse fra startretningen.'),
    'totalBreak': ('Total break', 'Putting', 'distance', 'TrackMans separate totalfelt for break.'),
    'elevation': ('Høydeforskjell', 'Putting', 'distance', 'Høydeforskjell i TrackMans målefelt.'),
    'bounces': ('Sprett', 'Putting', 'count', 'Antall registrerte sprett.'),
    'rollDeceleration': ('Rullebrems', 'Putting', 'unknown', 'TrackMans nedbremsingsfelt. Enheten er ikke verifisert; rå verdi vises.'),
    'rollPercentage': ('Rulleandel', 'Putting', 'unknown', 'TrackMans rulleandel. Skaleringen er ikke verifisert; rå verdi vises.'),
    'speedDrop': ('Fartsfall', 'Putting', 'unknown', 'TrackMans fartsfall. Skaleringen er ikke verifisert; rå verdi vises.'),
    'slopePercentageRise': ('Stigning', 'Putting', 'unknown', 'TrackMans stigningsfelt. Skaleringen er ikke verifisert; rå verdi vises.'),
    'slopePercentageSide': ('Sidehelling', 'Putting', 'unknown', 'TrackMans sidehelling. Skaleringen er ikke verifisert; rå verdi vises.'),
    'flatStimp': ('Flat stimp', 'Putting', 'unknown', 'TrackMans stimp for flat green; original verdi og enhet beholdes.'),
    'effectiveStimp': ('Effektiv stimp', 'Putting', 'unknown', 'Stimp-felt som tar hensyn til puttens helning; rå verdi vises.'),
    'gyroSpinAngle': ('Gyrospinnvinkel', 'Ball', 'angle', 'TrackMans separate gyrospinnvinkel.'),
    'landingHeight': ('Landingshøyde', 'Ballflukt', 'distance', 'TrackMans høydefelt for landing.'),
}
EVENT_LABELS = {'NormalShot': 'Slag', 'HoleOut': 'I hull', 'Rehit': 'Omslag', 'Gimme': 'Gimmie', 'AutoPutt': 'Automatisk putt', 'Drop': 'Drop'}
MEASUREMENT_PREFIXES = ('measurement.', 'normalizedMeasurement.')


def context_definition(key, language='nb'):
    meanings = {
        'id': ('Hendelses-ID', 'TrackMans identitet for hendelsen; brukes til sporbarhet, ikke til statistikk.'),
        'club': ('Registrert kølle', 'Køllekoden TrackMan har lagret på hendelsen.'),
        'shotNumber': ('Slagnummer', 'Hendelsens slagnummer på hullet, ikke et globalt løpenummer.'),
        'shotResult': ('Hendelsestype', 'Skiller slag, i hull, omslag, gimmie, auto-putt og drop.'),
        'shotsToAdd': ('Tilleggsslag', 'Ekstra score knyttet til hendelsen, for eksempel straff. Ikke ekstra svingmålinger.'),
        'launchLie': ('Startleie', 'Ballens registrerte leie før hendelsen.'),
        'finalLie': ('Sluttleie', 'Ballens registrerte leie etter hendelsen.'),
        'launchTime': ('Starttid', 'Tidspunktet TrackMan har registrert for hendelsens start.'),
        'finalTime': ('Sluttid', 'Tidspunktet TrackMan har registrert for hendelsens slutt.'),
        'movingTimeInSeconds': ('Bevegelsestid', 'TrackMans tidsfelt for hendelsen. Original representasjon beholdes.'),
    }
    if key in meanings:
        label, description = meanings[key]
    else:
        prefix = key.partition('.')[0]
        label = {'aimPoint': 'Målpunkt', 'launchPosition': 'Startposisjon', 'finalPosition': 'Sluttposisjon', 'dropPosition': 'Dropposisjon', 'videos': 'Videometadata'}.get(prefix, 'Slagkontekst')
        if prefix in {'aimPoint', 'launchPosition', 'finalPosition', 'dropPosition'}:
            description = label + ' i TrackMans banekontekst. Underfeltene er originale verdens-, steds- eller bildetransformasjoner; de brukes ikke som en svingmåling eller som mållinjerelativ spredning.'
        elif prefix == 'videos':
            description = 'Lenker og metadata på hendelsen. Ingen mediefiler lastes automatisk ned.'
        else:
            description = 'Et annet registrert kontekstfelt. Originalverdien kan undersøkes på enkeltslaget; ingen ukjent enhet eller betydning blir antatt.'
    return localize_context({'key': key, 'label': label, 'description': description}, language)


def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def populated(value):
    return value is not None and value != '' and (not isinstance(value, (dict, list)) or bool(value))


def flatten(value, prefix=''):
    """Include zero/False. Arrays are context, never independent swing samples."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key == '__typename' or not populated(child):
                continue
            yield from flatten(child, prefix + '.' + key if prefix else key)
    elif isinstance(value, list):
        if value:
            yield prefix, compact(value) if len(value) <= 8 and all(not isinstance(v, (dict, list)) for v in value) else {'items': len(value), 'open_detail': True}
    elif populated(value) and (not isinstance(value, float) or math.isfinite(value)):
        yield prefix, value


def compact(value):
    if isinstance(value, dict):
        return {k: compact(v) for k, v in own_record(value).items() if k != '__typename' and populated(v)}
    if isinstance(value, list):
        return [compact(v) for v in value]
    return value if not isinstance(value, float) or math.isfinite(value) else None


def metric_definition(key, language='nb'):
    if key.startswith('derived.'):
        definitions = {
            'distanceToPinBefore': ('Avstand til hullet · før', 'Distance to Pin (Before)', 'Horisontal avstand fra registrert startposisjon til hullets pinne.', 'Horizontal distance from the recorded launch position to the hole pin.'),
            'distanceToPinAfter': ('Avstand til hullet · etter', 'Distance to Pin (After)', 'Horisontal avstand fra registrert sluttposisjon til hullets pinne, også ved bom på green.', 'Horizontal distance from the recorded final position to the hole pin, including missed greens.'),
            'regulationProximity': ('Avstand etter reguleringsinnspill', 'Proximity (Regulation Approach)', 'Avstand etter slag 1 på par 3, slag 2 på par 4 og slag 3 på par 5. Putter og slag startet på greenen er utelatt; bom på green er med.', 'Distance after shot 1 on par 3, shot 2 on par 4 and shot 3 on par 5, using recorded shot numbers. Putts and shots starting on the green are excluded; missed greens remain included.'),
        }
        name = key.partition('.')[2]
        if name in definitions:
            nb, en, nb_description, en_description = definitions[name]
            label = nb if language == 'nb' else en
            return {'key':key, 'label':label, 'short_label':label, 'description':(nb_description if language == 'nb' else en_description) + (' Beregnet fra x/z-posisjoner i meter; ikke en ballfluktmåling.' if language == 'nb' else ' Calculated from recorded x/z positions in meters; not a launch measurement.'), 'group':'Beregnet' if language=='nb' else 'Derived', 'unit':'distance', 'raw_unit':'m', 'source':None, 'derived':True}
    return localize_metric(_metric_definition(key), language)


def _metric_definition(key):
    if key == 'shot.total':
        return {'key': key, 'label': 'Spilt lengde', 'group': 'Scorekort', 'unit': 'distance', 'raw_unit': 'm', 'description': 'Lengden som er registrert på scorekortets slaghendelse. Kan avvike fra TrackMans målefelt.', 'source': None}
    prefix, _, name = key.partition('.')
    known = METRICS.get(name) if '.' not in name else None
    if known:
        label, group, unit, description = known
        if prefix == 'normalizedMeasurement':
            label += ' · normalisert'
            description += ' Fra det særskilte normaliserte måleobjektet, ikke blandet med øvrige felt.'
        raw_unit = {'speed': 'm/s', 'distance': 'm', 'angle': '°', 'spin': 'rpm', 'time': 's', 'mm': 'm', 'cm': 'm', 'ratio': '', 'count': ''}.get(unit, 'ukjent')
        return {'key': key, 'label': label, 'group': group, 'unit': unit, 'raw_unit': raw_unit, 'description': description, 'source': SOURCES.get(name, DEFINITIONS)}
    return {'key': key, 'label': name or key, 'group': 'Andre målefelt', 'unit': 'unknown', 'raw_unit': 'ukjent', 'description': 'Et tilgjengelig tallfelt uten verifisert definisjon eller enhet. Originalverdien vises uten konvertering.', 'source': None}


def shot_key(phase, hole_index, index, shot):
    value = ':'.join(map(str, (phase, hole_index, index, shot.get('id', ''))))
    return hashlib.sha256(value.encode()).hexdigest()[:24]


def iter_shots(card):
    for phase, holes in [('round', card.get('holes') or []), ('playoff', card.get('playOffHoles') or [])]:
        for hole_index, hole in enumerate(holes):
            if not isinstance(hole, dict):
                continue
            for index, shot in enumerate(hole.get('shots') or []):
                if isinstance(shot, dict):
                    yield phase, hole_index, hole, index, shot


def event_row(model, phase, hole_index, hole, index, raw, language='en'):
    """One original observation, including events without launch measurements."""
    values = {}; context = {}
    for path, value in flatten(own_record(raw)):
        if path.startswith(MEASUREMENT_PREFIXES) and finite_number(value) and path.rsplit('.', 1)[-1].lower() not in {'id', 'dbid'}:
            values[path] = value
        elif path == 'total' and finite_number(value):
            values['shot.total'] = value
        else:
            context[path] = value
    result = raw.get('shotResult')
    geometry = shot_geometry(hole, raw)
    values.update(geometry['values'])
    eligible = is_physical_shot(hole, raw)
    label = EVENT_LABELS.get(result, 'Uklassifisert hendelse') if language == 'nb' else EVENTS.get(result, 'Unclassified Event')
    if result == 'Gimme' and eligible:
        label = 'Slag · gimmie gitt etterpå' if language == 'nb' else 'Shot · Gimme Given Afterwards'
    return {'key': shot_key(phase, hole_index, index, raw), 'round_id': model.id, 'hole': hole.get('holeNumber'), 'par': hole.get('par'), 'phase': phase, 'number': raw.get('shotNumber'), 'club': raw.get('club') or 'Ukjent kølle', 'lie': raw.get('launchLie') or 'Ukjent leie', 'result': result or 'Unknown', 'event_label': label, 'eligible': eligible, 'regulation_approach': geometry['regulation_approach'], 'approach_green': green_hit(raw.get('finalLie')), 'values': values, 'context': context}


PREVIEW_FIELDS = ('ballSpeed', 'clubSpeed', 'clubPath', 'spinRate', 'carry', 'total',
                  'smashFactor', 'attackAngle', 'faceAngle', 'faceToPath', 'spinAxis',
                  'launchAngle', 'launchDirection', 'dynamicLoft', 'maxHeight',
                  'landingAngle', 'hangTime', 'swingDirection', 'swingPlane')


def shot_preview(event, language='en'):
    """Populated central measurements; presentation only, no imputed values."""
    if not event['eligible']:
        return []
    keys = ['shot.total'] + [prefix + '.' + name for prefix in ('measurement', 'normalizedMeasurement')
                             for name in PREVIEW_FIELDS]
    metrics = []
    for key in keys:
        value = event['values'].get(key)
        if not finite_number(value):
            continue
        definition = metric_definition(key, language)
        kind = definition['unit']
        unit = {'speed': 'mph', 'distance': 'm', 'angle': '°', 'spin': 'rpm',
                'time': 's', 'ratio': ''}.get(kind, definition['raw_unit'])
        display = value * (3600 / 1609.344) if kind == 'speed' else value
        precision = 0 if kind == 'spin' else 2 if kind == 'ratio' else 1
        metrics.append({'key': key, 'label': definition['label'], 'description': definition['description'],
                        'unit': unit, 'value': format(display, '.' + str(precision) + 'f').replace('.', ','),
                        'speed_ms': value if kind == 'speed' else None})
    return metrics


def round_shot_view(user_id, round_id, language='en'):
    """Hole scores are authoritative; a concession is a separate display row."""
    pair = _round_archive(user_id, round_id)
    empty = {'groups': [], 'score': None, 'scored_holes': 0, 'gimmes': 0, 'to_par': None}
    if not pair:
        return empty
    archive, model = pair
    card = json.loads(archive.payload)
    if not isinstance(card, dict) or card.get('kind') != 'CoursePlay':
        return empty
    groups = []
    for phase, holes in [('round', card.get('holes') or []), ('playoff', card.get('playOffHoles') or [])]:
        for hi, hole in enumerate(holes):
            if not isinstance(hole, dict):
                continue
            rows = []
            for index, raw in enumerate(hole.get('shots') or []):
                if not isinstance(raw, dict):
                    continue
                event = event_row(model, phase, hi, hole, index, raw, language)
                conceded = bool(raw.get('shotResult') == 'Gimme' and not event['eligible']
                                and (raw.get('finalLie') == 'HoleCup' or
                                     (hole.get('gimmeWasGiven') is True and stroke_number(hole.get('grossScore'))
                                      and stroke_number(raw.get('shotNumber')) == stroke_number(hole.get('grossScore')))))
                event.update(synthetic=False, conceded=conceded, distance_after=0.0 if conceded else shot_geometry(hole, raw)['distance_after'],
                             concession_after=gimme_follows_shot(hole, raw), number_uncertain=False)
                # A concession has no measured stroke length. Keep all raw
                # measurements available through the original detail link.
                event['display_total'] = event['values'].get('shot.total') if event['eligible'] else None
                event['preview_metrics'] = shot_preview(event, language)
                rows.append(event)
            concession = missing_gimme(hole)
            if concession:
                rows.append({'synthetic': True, 'conceded': True, 'key': None, 'hole': hole.get('holeNumber'),
                             'phase': phase, 'number': concession['number'], 'club': None,
                             'event_label': 'Gimmie · +1 slag', 'result': 'Gimme', 'eligible': False,
                             'display_total': None, 'distance_after': 0.0, 'concession_after': False,
                             'number_uncertain': concession['number_uncertain'], 'preview_metrics': []})
            score = stroke_number(hole.get('grossScore')) if hole.get('isPlayed') is not False else None
            par = stroke_number(hole.get('par'))
            length = hole.get('distance')
            groups.append({'number': hole.get('holeNumber'), 'phase': phase, 'par': par,
                           'length': length if finite_number(length) and length > 0 else None,
                           'score': score, 'to_par': score - par if score is not None and par else None,
                           'gimme': hole.get('gimmeWasGiven') is True, 'rows': rows})
    scored = [g for g in groups if g['phase'] == 'round' and g['score'] is not None]
    return {'groups': groups, 'score': sum(g['score'] for g in scored) if scored else None,
            'scored_holes': len(scored), 'gimmes': sum(g['gimme'] for g in scored),
            'to_par': sum(g['to_par'] for g in scored) if scored and all(g['to_par'] is not None for g in scored) else None}


def round_shot_list(user_id, round_id, language='en'):
    """All recorded positions, without analysis filters or reference deduplication."""
    pair = _round_archive(user_id, round_id)
    if not pair:
        return []
    archive, model = pair
    card = json.loads(archive.payload)
    if not isinstance(card, dict) or card.get('kind') != 'CoursePlay':
        return []
    return [event_row(model, phase, hi, hole, i, raw, language)
            for phase, hi, hole, i, raw in iter_shots(card)]


def _round_archive(user_id, round_id):
    return db.session.query(TrackManArchive, TrackManRound).join(TrackManRound, and_(TrackManRound.user_id == TrackManArchive.user_id, TrackManRound.remote_id == TrackManArchive.remote_id)).filter(TrackManArchive.user_id == user_id, TrackManRound.user_id == user_id, TrackManRound.id == round_id, TrackManArchive.category == 'scorecards').first()


def swing_dataset(user_id, round_id=None, language='en'):
    query = db.session.query(TrackManArchive, TrackManRound).join(TrackManRound, and_(TrackManRound.user_id == TrackManArchive.user_id, TrackManRound.remote_id == TrackManArchive.remote_id)).filter(TrackManArchive.user_id == user_id, TrackManRound.user_id == user_id, TrackManArchive.category == 'scorecards')
    if round_id is not None:
        query = query.filter(TrackManRound.id == round_id)
    query = query.order_by(TrackManRound.started_at.desc(), TrackManRound.id.desc())
    events = []; rounds = []; metrics = Counter(); physical_metrics = Counter(); contexts = Counter(); duplicates = 0
    for archive, model in query.yield_per(1):
        card = json.loads(archive.payload)
        if not isinstance(card, dict) or card.get('kind') != 'CoursePlay':
            continue
        team = card.get('isTeamScorecard')
        r = {'id': model.id, 'archive_id': archive.id, 'course': model.course_name, 'date': model.started_at.isoformat() if model.started_at else None, 'environment': model.environment, 'scope': 'team' if team is True else 'individual' if team is False else 'unknown', 'completed': bool(model.completed), 'events': 0, 'shots': 0}
        r['holes'] = [{'phase': phase, 'number': hole.get('holeNumber'), 'par': hole.get('par'), 'played': hole.get('isPlayed')}
                      for phase, holes in [('round', card.get('holes') or []), ('playoff', card.get('playOffHoles') or [])]
                      for hole in holes if isinstance(hole, dict)]
        seen = set()
        for phase, hole_index, hole, index, raw in iter_shots(card):
            # Repeated IDs within one round are references, not extra swings.
            # Missing IDs never collapse independent observations.
            identity = raw.get('id') if isinstance(raw.get('id'), (str, int)) and not isinstance(raw.get('id'), bool) else None
            if isinstance(identity, str) and not identity.strip():
                identity = None
            if identity is not None and identity in seen:
                duplicates += 1
                continue
            if identity is not None:
                seen.add(identity)
            event = event_row(model, phase, hole_index, hole, index, raw, language)
            values, context, eligible = event['values'], event['context'], event['eligible']
            metrics.update(values.keys())
            if eligible:
                physical_metrics.update(values.keys())
            contexts.update(context.keys())
            events.append(event)
            r['events'] += 1; r['shots'] += int(eligible)
        rounds.append(r)
    # Keep owned rounds without readable shot archives selectable. A deep link
    # to such a round must show an empty selection, never fall back to all data.
    missing_query = TrackManRound.query.filter_by(user_id=user_id).filter(TrackManRound.id.notin_([r['id'] for r in rounds]))
    if round_id is not None:
        missing_query = missing_query.filter_by(id=round_id)
    for model in missing_query.all():
        team = json.loads(model.summary).get('team')
        rounds.append({'id': model.id, 'archive_id': None, 'course': model.course_name, 'date': model.started_at.isoformat() if model.started_at else None, 'environment': model.environment, 'scope': 'team' if team is True else 'individual' if team is False else 'unknown', 'completed': bool(model.completed), 'events': 0, 'shots': 0})
    rounds.sort(key=lambda r: (r['date'] or '', r['id']), reverse=True)
    definitions = [{**metric_definition(key, language), 'count': count, 'physical_count': physical_metrics[key]} for key, count in metrics.items()]
    definitions.sort(key=lambda d: (d['group'], d['label'], d['key']))
    return {'rounds': rounds, 'events': events, 'metrics': definitions, 'context_fields': [{**context_definition(k, language), 'count': n} for k, n in sorted(contexts.items())], 'totals': {'rounds': len(rounds), 'events': len(events), 'physical_shots': sum(e['eligible'] for e in events), 'duplicate_events_omitted': duplicates}, 'method': 'hole-score-confirmed-gimme-v2', 'speed_default': 'mph', 'field_language':language}


def swing_shot_detail(user_id, round_id, key, language='en'):
    pair = _round_archive(user_id, round_id)
    if not pair:
        return None
    archive, model = pair
    card = json.loads(archive.payload)
    if card.get('kind') != 'CoursePlay':
        return None
    for phase, hole_index, hole, index, shot in iter_shots(card):
        if shot_key(phase, hole_index, index, shot) == key:
            event = event_row(model, phase, hole_index, hole, index, shot, language)
            return {'raw': compact(shot), 'archive_id': archive.id, 'round_id': model.id, 'geometry':map_geometry(hole, shot), 'event': event,
                    'metrics': [metric_definition(k, language) for k in event['values']],
                    'context_fields': [context_definition(k, language) for k in event['context']]}
    return None


def pack_dataset(data):
    """Dictionary-encode repeated field names, without rounding any values.

    The browser expands this request-local transport representation once.
    Large trajectories remain lazy through the owner-scoped shot endpoint.
    """
    metric_keys = [m['key'] for m in data['metrics']]
    context_keys = [m['key'] for m in data['context_fields']]
    return {**data, 'encoding': 'columns-v1', 'events': [{**row, 'values': [row['values'].get(key) for key in metric_keys], 'context': [row['context'].get(key) for key in context_keys]} for row in data['events']]}
