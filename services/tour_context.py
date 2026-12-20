"""Explicit tour identity, with a conservative compatibility path for legacy rows."""
from sqlalchemy import and_, or_, false, func
from extensions import db
from models import Round, Series
from services.balletour import TOUR_NAMES, get_balletour_series, series_season


def series_round_condition(series):
    if series is None:
        return false()
    if not series_season(series):
        # Other legacy series still calculate over their configured course.
        return Round.course_id == series.course_id
    if series_season(series) != 2026:
        return and_(Round.series_id.isnot(None), Round.series_id == series.id)
    return or_(
        and_(Round.series_id.isnot(None), Round.series_id == series.id),
        and_(Round.series_id.is_(None), Round.tour_context_set.is_(False), Round.course_id == series.course_id),
    )


def is_series_round(round_obj, series):
    if not series:
        return False
    if not series_season(series):
        return round_obj.course_id == series.course_id
    if getattr(round_obj, "series_id", None) is not None or getattr(round_obj, "tour_context_set", False):
        return round_obj.series_id == series.id
    return series_season(series) == 2026 and round_obj.course_id == series.course_id


def tour_series():
    return Series.query.filter(func.lower(Series.name).in_(TOUR_NAMES)).all()


def balletour_condition():
    return or_(false(), *(series_round_condition(series) for series in tour_series()))


def round_series(round_obj):
    return next((series for series in tour_series() if is_series_round(round_obj, series)), None)


def is_balletour_round(round_obj):
    return round_series(round_obj) is not None


def exclude_balletour(query):
    return query.filter(~balletour_condition())


def migrate_legacy_tour_context():
    """Run after schema preflight; preserve the former course-based classification.

    No scores/archives are rewritten. A marked private round remains private on
    every later startup, including after tour configuration changes.
    """
    series = get_balletour_series(2026)
    if series is not None:
        Round.query.filter(Round.tour_context_set.is_(False), Round.series_id.is_(None), Round.course_id == series.course_id).update(
            {Round.series_id: series.id, Round.tour_context_set: True}, synchronize_session=False
        )
    Round.query.filter(Round.tour_context_set.is_(False)).update(
        {Round.tour_context_set: True}, synchronize_session=False
    )
    db.session.commit()
