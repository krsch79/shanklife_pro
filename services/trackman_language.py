"""TrackMan field terminology. English is the default for every account.

Full names use TrackMan parameter terminology; shortened names are unambiguous
presentation abbreviations. Original API keys and units never change.
"""
import re
from extensions import db
from services.trackman_models import TrackManPreference

def field_language(user_id):
    preference = db.session.get(TrackManPreference, user_id)
    return preference.field_language if preference and preference.field_language in {'en', 'nb'} else 'en'


def words(value):
    return {'id':'ID','dbId':'DB ID','utm':'UTM','gps':'GPS'}.get(value, re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', value).replace('_', ' ').title())


# name: (official/full label, description, optional shortened label)
ENGLISH = {
 'ballSpeed': ('Ball Speed', 'Ball speed immediately after impact.', 'Ball Speed'),
 'clubSpeed': ('Club Speed', 'Speed of the club head just before impact.', 'Club Speed'),
 'smashFactor': ('Smash Factor', 'Ball speed divided by club speed.', 'Smash Factor'),
 'attackAngle': ('Attack Angle', 'Vertical direction of club-head movement through impact.', 'Attack Ang.'),
 'clubPath': ('Club Path', 'Horizontal direction of club-head movement relative to the target line.', 'Club Path'),
 'faceAngle': ('Face Angle', 'Direction of the club face relative to the target line at impact.', 'Face Angle'),
 'faceToPath': ('Face to Path', 'Face angle relative to club path, rather than the target line.', 'Face to Path'),
 'dynamicLoft': ('Dynamic Loft', 'Vertical orientation of the club face at impact.', 'Dyn. Loft'),
 'dynamicLie': ('Dynamic Lie', 'Shaft angle relative to the ground at impact.', 'Dyn. Lie'),
 'spinLoft': ('Spin Loft', 'Angle between club-head movement and face orientation.', 'Spin Loft'),
 'spinRate': ('Spin Rate', 'Ball revolutions per minute after impact.', 'Spin Rate'),
 'spinAxis': ('Spin Axis', 'Tilt of the ball rotation axis.', 'Spin Axis'),
 'spinAxisActual': ('Spin Axis (Actual)', 'The separate actual variant of TrackMan spin axis.', 'Spin Axis (Actual)'),
 'dPlaneTilt': ('D-Plane Tilt', 'Expected spin-axis tilt from club delivery, without gear effect.', 'D-Plane Tilt'),
 'launchAngle': ('Launch Angle', 'Vertical launch direction of the ball.', 'Launch Ang.'),
 'launchDirection': ('Launch Direction', 'Horizontal launch direction relative to the target line.', 'Launch Dir.'),
 'carry': ('Carry', 'Straight-line carry to the point at the same elevation as the launch position.', 'Carry'),
 'carryActual': ('Carry (Actual)', 'Actual landing carry, kept separate from same-elevation carry.', 'Carry (Actual)'),
 'total': ('Total (Launch Data)', 'TrackMan launch-data total distance, including calculated roll; separate from scorecard played distance.', 'Total (Launch)'),
 'totalActual': ('Total (Actual)', 'Actual variant of total distance, separate from scorecard played distance.', 'Total (Actual)'),
 'carrySide': ('Carry Side', 'Lateral distance from the target line at same-elevation carry.', 'Carry Side'),
 'carrySideActual': ('Carry Side (Actual)', 'Actual lateral landing distance from the target line.', 'Carry Side (Actual)'),
 'side': ('Side', 'TrackMan separate side field; not combined with carry side.', 'Side'),
 'totalSide': ('Total Side', 'Lateral distance from the target line at the calculated final position.', 'Total Side'),
 'totalSideActual': ('Total Side (Actual)', 'Actual variant of lateral distance at the final position.', 'Total Side (Actual)'),
 'curve': ('Curve', 'Lateral movement from the initial launch direction to carry.', 'Curve'),
 'curveActual': ('Curve (Actual)', 'Actual variant of lateral ball-flight curve.', 'Curve (Actual)'),
 'maxHeight': ('Height', 'Maximum ball height above launch elevation.', 'Height'),
 'hangTime': ('Hang Time', 'Flight time to carry at launch elevation.', 'Hang Time'),
 'landingAngle': ('Landing Angle', 'Ball-flight angle when returning to launch elevation.', 'Landing Ang.'),
 'landingAngleActual': ('Landing Angle (Actual)', 'Actual variant of landing angle.', 'Landing Ang. (Actual)'),
 'lastData': ('Last Data', 'Distance to the last recorded point in ball flight.', 'Last Data'),
 'impactHeight': ('Impact Height', 'Vertical impact location relative to the club-face center.', 'Impact Height'),
 'impactOffset': ('Impact Offset', 'Lateral impact location relative to the club-face center.', 'Impact Offset'),
 'lowPointDistance': ('Low Point Distance', 'Distance to the low point of the club-head arc.', 'Low Point Dist.'),
 'lowPointHeight': ('Low Point Height', 'Vertical low-point offset relative to club position at impact.', 'Low Point Height'),
 'lowPointSide': ('Low Point Side', 'Lateral low-point offset across the target line.', 'Low Point Side'),
 'swingDirection': ('Swing Direction', 'Swing-plane direction relative to the target line.', 'Swing Dir.'),
 'swingPlane': ('Swing Plane', 'Vertical angle of the swing plane relative to horizontal.', 'Swing Plane'),
 'swingRadius': ('Swing Radius', 'Radius of the club-head swing arc.', 'Swing Radius'),
 'distanceFromPin': ('From Pin (Carry)', 'Distance from the landing point to the pin.', 'From Pin (Carry)'),
 'distanceFromPinTotal': ('From Pin (Total)', 'Distance from the final ball position to the pin.', 'From Pin (Total)'),
 'targetDistance': ('Target Distance', 'Distance from the launch position to the selected target.', 'Target Dist.'),
 'backswingTime': ('Backswing Time', 'Duration of the backswing in the TrackMan field.', 'Backswing Time'),
 'forwardswingTime': ('Forward Swing Time', 'Duration of the forward swing in the TrackMan field.', 'Forward Swing Time'),
 'tempo': ('Tempo', 'Ratio of backswing time to forward-swing time.', 'Tempo'),
 'strokeLength': ('Stroke Length', 'Length of the putter movement during the backswing.', 'Stroke Length'),
 'rollSpeed': ('Roll Speed', 'Ball speed during the rolling phase.', 'Roll Speed'),
 'skidDistance': ('Skid Distance', 'Distance the ball skids before rolling.', 'Skid Dist.'),
 'entrySpeedDistance': ('Entry Speed Distance', 'Distance to TrackMan entry-speed position.', 'Entry Speed Dist.'),
 'break': ('Break', 'Lateral movement of the ball relative to its launch direction.', 'Break'),
 'totalBreak': ('Total Break', 'TrackMan separate total-break field.', 'Total Break'),
 'elevation': ('Elevation', 'Elevation difference in the TrackMan field.', 'Elevation'),
 'bounces': ('Bounces', 'Number of recorded bounces.', 'Bounces'),
 'rollDeceleration': ('Roll Deceleration', 'TrackMan deceleration field. Its unit is unverified; the raw value is shown.', 'Roll Decel.'),
 'rollPercentage': ('Roll Percentage', 'TrackMan roll-percentage field. Scaling is unverified; the raw value is shown.', 'Roll %'),
 'speedDrop': ('Speed Drop', 'TrackMan speed-drop field. Scaling is unverified; the raw value is shown.', 'Speed Drop'),
 'slopePercentageRise': ('Slope Percentage Rise', 'TrackMan rise/slope field. Scaling is unverified; the raw value is shown.', 'Slope Rise'),
 'slopePercentageSide': ('Slope Percentage Side', 'TrackMan lateral-slope field. Scaling is unverified; the raw value is shown.', 'Slope Side'),
 'flatStimp': ('Flat Stimp', 'TrackMan stimp for a flat green. Original value and unit are retained.', 'Flat Stimp'),
 'effectiveStimp': ('Effective Stimp', 'Stimp accounting for putting slope; the raw value is retained.', 'Effective Stimp'),
 'gyroSpinAngle': ('Gyro Spin Angle', 'TrackMan separate gyro-spin-angle field.', 'Gyro Spin Ang.'),
 'landingHeight': ('Landing Height', 'TrackMan landing-height field.', 'Landing Height'),
}
GROUPS = {'Ball':'Ball','Kølle':'Club','Ballflukt':'Ball Flight','Sving':'Swing','Treffpunkt':'Impact','Putting':'Putting','Scorekort':'Scorecard','Andre målefelt':'Other Measurements','Beregnet':'Derived'}
EVENTS = {'NormalShot':'Shot','HoleOut':'Holed Out','Rehit':'Rehit','Gimme':'Gimme','AutoPutt':'Automatic Putt','Drop':'Drop'}
CONTEXT = {
 'id': ('Event ID', 'TrackMan event identity for traceability; not a statistical measurement.'),
 'club': ('Recorded Club', 'Club code recorded by TrackMan.'),
 'shotNumber': ('Shot Number', 'Recorded shot number on the hole; not a global row number.'),
 'shotResult': ('Event Type', 'Recorded physical shot, holed out, rehit, gimme, automatic putt or drop.'),
 'shotsToAdd': ('Additional Strokes', 'Extra score assigned to the event, such as a penalty. These are not extra measured swings.'),
 'launchLie': ('Launch Lie', 'Recorded ball lie before the event.'),
 'finalLie': ('Final Lie', 'Recorded ball lie after the event.'),
 'launchTime': ('Launch Time', 'Recorded event start time.'),
 'finalTime': ('Final Time', 'Recorded event end time.'),
 'movingTimeInSeconds': ('Moving Time', 'TrackMan movement-time field. Original representation is retained.'),
}


def localize_context(definition, language):
    if language == 'nb': return definition
    key = definition['key']
    label, description = CONTEXT.get(key, (' · '.join(words(p) for p in key.split('.')), 'Recorded shot context; original values are available in shot details. No unverified unit is assumed.'))
    if key.startswith(('launchPosition.', 'finalPosition.', 'aimPoint.', 'dropPosition.')):
        description = 'Recorded position in TrackMan world, geographic or image coordinates. It is not a target-line dispersion measurement.'
    return {**definition, 'label': label, 'description': description}


def localize_metric(definition, language):
    if language == 'nb': return {**definition, 'short_label': definition['label']}
    key = definition['key']; prefix, _, name = key.partition('.')
    if key == 'shot.total':
        label, description, short = 'Played Distance', 'Distance recorded on the scorecard shot event. Kept separate from launch-data total distance.', 'Played Dist.'
    elif name in ENGLISH:
        label, description, short = ENGLISH[name]
    else:
        label, description, short = name or key, 'Available numeric field with an unverified definition or unit. Original values are shown without conversion.', name or key
    if prefix == 'normalizedMeasurement':
        label += ' (Normalized)'; short += ' (Norm.)'; description += ' From the separate normalized measurement object; not mixed with actual/raw measurements.'
    return {**definition, 'label': label, 'short_label': short, 'description': description,
            'group': GROUPS.get(definition['group'], definition['group']),
            'raw_unit': 'unverified' if definition['raw_unit'] == 'ukjent' else definition['raw_unit']}
