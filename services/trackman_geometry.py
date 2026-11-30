"""Derived proximity in meters and safe GPS endpoints; original archives are immutable."""
import math

PHYSICAL = {'NormalShot', 'HoleOut', 'Rehit'}


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def horizontal_distance(position, pin):
    if not all(isinstance(p, dict) and all(finite(p.get(k)) for k in ('x', 'z')) for p in (position, pin)):
        return None
    result = math.hypot(position['x'] - pin['x'], position['z'] - pin['z'])
    return result if math.isfinite(result) else None


def shot_geometry(hole, shot):
    """x/z are TrackMan's meter coordinates, y is elevation. GPS is separate."""
    pin = hole.get('pinPosition')
    before = horizontal_distance(shot.get('launchPosition'), pin)
    after = horizontal_distance(shot.get('finalPosition'), pin)
    physical = shot.get('shotResult') in PHYSICAL
    par, number = hole.get('par'), shot.get('shotNumber')
    approach = bool(physical and shot.get('club') not in (None, '', 'Putter')
                    and shot.get('launchLie') not in ('Green', 'HoleCup')
                    and hole.get('isPlayed') is not False
                    and finite(par) and par in (3, 4, 5)
                    and finite(number) and number == par - 2)
    values = {}
    if physical:
        if before is not None: values['derived.distanceToPinBefore'] = before
        if after is not None: values['derived.distanceToPinAfter'] = after
        if approach and after is not None: values['derived.regulationProximity'] = after
    return {'values': values, 'regulation_approach': approach,
            'green_hit': shot.get('finalLie') in ('Green', 'HoleCup'),
            'distance_before': before, 'distance_after': after}


def gps(position):
    location = position.get('worldLocation') if isinstance(position, dict) else None
    if not isinstance(location, dict): return None
    lat, lon = location.get('latitude'), location.get('longitude')
    if finite(lat) and finite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180:
        return {'lat': lat, 'lng': lon}
    return None


def map_geometry(hole, shot):
    derived = shot_geometry(hole, shot)
    return {'start': gps(shot.get('launchPosition')), 'end': gps(shot.get('finalPosition')),
            'pin': gps(hole.get('pinPosition')), 'physical': shot.get('shotResult') in PHYSICAL,
            'distance_before': derived['distance_before'], 'distance_after': derived['distance_after'],
            'method': 'recorded-endpoints', 'distance_unit': 'm'}


def green_hit(lie):
    if lie in ('Green','HoleCup'): return True
    if lie in ('Tee','Fairway','Rough','Sand','Fringe','Water','OutOfBounds','SemiRough','Semirough','Bunker','DeepRough','Deeprough','Scrub','Mulch','Earth','Concrete'): return False
    return None
