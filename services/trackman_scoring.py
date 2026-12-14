"""Interpret concessions from hole score context; never mutate source records."""
import math


def stroke_number(value):
    return int(value) if (isinstance(value, (int, float)) and not isinstance(value, bool)
                          and math.isfinite(value) and value > 0 and int(value) == value) else None


def last_numbered_shot(hole):
    shots = [s for s in hole.get('shots') or [] if isinstance(s, dict) and stroke_number(s.get('shotNumber'))]
    return max(enumerate(shots), key=lambda item: (item[1]['shotNumber'], item[0]))[1] if shots else None


def gimme_follows_shot(hole, shot):
    """TrackMan sometimes tags the actual preceding swing as Gimme.

    Require agreement between completed-hole score, concession flag, terminal
    shot number and green result. Measurement presence alone proves nothing.
    """
    score, number = stroke_number(hole.get('grossScore')), stroke_number(shot.get('shotNumber'))
    terminal = last_numbered_shot(hole)
    identity = shot.get('id')
    valid_identity = (isinstance(identity, (str, int)) and not isinstance(identity, bool)
                      and (not isinstance(identity, str) or bool(identity.strip())))
    same_terminal = bool(terminal and stroke_number(terminal.get('shotNumber')) == number
                         and (terminal is shot or (valid_identity and isinstance(terminal.get('id'), (str, int))
                                                  and not isinstance(terminal.get('id'), bool) and terminal.get('id') == identity)))
    return bool(hole.get('gimmeWasGiven') is True and hole.get('isPlayed') is not False
                and hole.get('isEdited') is not True and score and number == score - 1
                and same_terminal and shot.get('finalLie') == 'Green')


def is_physical_shot(hole, shot):
    if shot.get('shotResult') in ('NormalShot', 'HoleOut', 'Rehit'):
        return True
    total = shot.get('total')
    return bool(shot.get('shotResult') == 'Gimme' and gimme_follows_shot(hole, shot)
                and shot.get('club') and isinstance(total, (int, float))
                and not isinstance(total, bool) and math.isfinite(total) and total > 0)


def missing_gimme(hole):
    """One explicit hole-level concession, unless already a separate event."""
    if hole.get('gimmeWasGiven') is not True or hole.get('isPlayed') is False:
        return None
    last = last_numbered_shot(hole)
    score = stroke_number(hole.get('grossScore'))
    if last and last.get('shotResult') == 'Gimme' and (
            last.get('finalLie') == 'HoleCup' or (score and stroke_number(last.get('shotNumber')) == score)):
        return None
    known_number = bool(last and score and gimme_follows_shot(hole, last))
    return {'number': score if known_number else None, 'source': 'hole.gimmeWasGiven',
            'number_uncertain': not known_number}
