from datetime import datetime
from zoneinfo import ZoneInfo

from flask import g, has_request_context
from sqlalchemy import func

from models import Player, Series, SeriesPlayer

BALLETOUR_SERIES_NAME = "Balletour"
SEASONS = {2026: BALLETOUR_SERIES_NAME, 2027: "BalleTour 2027"}
TOUR_NAMES = tuple(name.lower() for name in SEASONS.values())


def current_season():
    return 2027 if datetime.now(ZoneInfo("Europe/Oslo")).year >= 2027 else 2026


def selected_season():
    if has_request_context() and "tour_season" in g:
        return g.tour_season
    return current_season()


def series_season(series):
    return next((year for year, name in SEASONS.items() if name.lower() == series.name.lower()), None)


def get_balletour_series(year=None):
    name = SEASONS[selected_season() if year is None else year]
    return Series.query.filter(func.lower(Series.name) == name.lower()).first()


def get_balletour_course_id():
    series = get_balletour_series()
    if not series:
        return None
    return series.course_id


def get_balletour_memberships():
    series = get_balletour_series()
    if not series:
        return []

    return (
        SeriesPlayer.query.filter_by(series_id=series.id)
        .join(Player)
        .order_by(SeriesPlayer.display_order.asc(), Player.name.asc())
        .all()
    )


def get_balletour_players():
    return [membership.player for membership in get_balletour_memberships()]


def is_balletour_player(user):
    if not user or not user.player_id:
        return False

    series = get_balletour_series(current_season())
    if not series:
        return False

    return (
        SeriesPlayer.query.filter_by(
            series_id=series.id,
            player_id=user.player_id,
        ).first()
        is not None
    )
