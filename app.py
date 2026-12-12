# Generated: 2026-04-18 01:35 Europe/Oslo
# Version: 1.0.0

import os
from datetime import timedelta
from pathlib import Path

from flask import Flask, abort, g, jsonify, make_response, redirect, request, send_file, session, url_for
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash

from extensions import db
from services import trackman_models  # Register private archive tables before create_all.
from routes.trackman import trackman_bp
from models import Club, Course, CourseHole, Player, Round, RoundPlayer, User
from services.version import APP_VERSION
from services.sportsmode import product_access
from routes.main import main_bp
from routes.players import players_bp
from routes.courses import courses_bp
from routes.rounds import rounds_bp
from routes.leaderboard import leaderboard_bp
from routes.auth import auth_bp
from routes.profile import profile_bp
from routes.admin import admin_bp
from routes.series import series_bp
from routes.stats import stats_bp
from routes.balletour import balletour_bp
from routes.starttider import starttider_bp
from routes.golfbox_scores import golfbox_scores_bp
from routes.api import api_bp
from services.balletour import get_balletour_series, is_balletour_player
from services.golfbox import migrate_golfbox_password_tokens
from services.physical_holes import assign_physical_identities_from_loop_signatures, infer_physical_hole_identity
from services.play_formats import MATCHPLAY, STROKE_PLAY, matchplay_hole_result_label, play_format_label
from services.round_length import round_length_label
from services.time import format_server_datetime


def maintenance_file_path(app):
    configured_path = os.environ.get("SHANKLIFE_MAINTENANCE_FILE", "").strip()
    if configured_path:
        return Path(configured_path)
    return Path(app.instance_path) / "maintenance.lock"


def load_env_file():
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def ensure_schema_updates(app):
    with app.app_context():
        inspector = inspect(db.engine)
        table_names = set(inspector.get_table_names())

        def add_column_if_missing(table, column, ddl):
            if table not in table_names:
                return
            columns = {col["name"] for col in inspector.get_columns(table)}
            if column not in columns:
                with db.engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))

        if "round_players" in table_names:
            add_column_if_missing("round_players", "selected_tee_id", "selected_tee_id INTEGER")
            add_column_if_missing(
                "round_players",
                "tracks_stats",
                "tracks_stats BOOLEAN DEFAULT 0 NOT NULL",
            )

        if "players" in table_names:
            add_column_if_missing("players", "gender", "gender VARCHAR(10) DEFAULT 'male'")
            add_column_if_missing("players", "profile_image_filename", "profile_image_filename VARCHAR(255)")
            add_column_if_missing("players", "legacy_source", "legacy_source VARCHAR(50)")
            add_column_if_missing("players", "legacy_id", "legacy_id INTEGER")

        if "courses" in table_names:
            add_column_if_missing("courses", "legacy_source", "legacy_source VARCHAR(50)")
            add_column_if_missing("courses", "legacy_id", "legacy_id INTEGER")

        if "rounds" in table_names:
            add_column_if_missing("rounds", "series_id", "series_id INTEGER")
            add_column_if_missing("rounds", "tour_context_set", "tour_context_set BOOLEAN DEFAULT 0 NOT NULL")
            with db.engine.begin() as conn:
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_rounds_series_id ON rounds (series_id)"))
            add_column_if_missing("rounds", "played_hole_count", "played_hole_count INTEGER")
            add_column_if_missing("rounds", "starting_hole_number", "starting_hole_number INTEGER")
            add_column_if_missing("rounds", "play_format", "play_format VARCHAR(30) DEFAULT 'stroke_play' NOT NULL")
            add_column_if_missing("rounds", "stats_user_id", "stats_user_id INTEGER")
            add_column_if_missing("rounds", "weather_json", "weather_json TEXT")
            add_column_if_missing("rounds", "notes", "notes TEXT")
            add_column_if_missing("rounds", "legacy_source", "legacy_source VARCHAR(50)")
            add_column_if_missing("rounds", "legacy_id", "legacy_id INTEGER")

        if "round_images" in table_names:
            add_column_if_missing("round_images", "hole_number", "hole_number INTEGER")

        if "score_entries" in table_names:
            add_column_if_missing("score_entries", "tee_club_id", "tee_club_id INTEGER")
            add_column_if_missing("score_entries", "hole_result", "hole_result VARCHAR(20)")

        if "course_holes" in table_names:
            add_column_if_missing("course_holes", "physical_course_group", "physical_course_group VARCHAR(120)")
            add_column_if_missing("course_holes", "physical_loop", "physical_loop VARCHAR(80)")
            add_column_if_missing("course_holes", "physical_hole_number", "physical_hole_number INTEGER")

        if "score_stats" in table_names:
            add_column_if_missing("score_stats", "last_putt_distance_m", "last_putt_distance_m FLOAT")

        if "ai_fix_requests" in table_names:
            add_column_if_missing("ai_fix_requests", "github_issue_number", "github_issue_number INTEGER")
            add_column_if_missing("ai_fix_requests", "github_issue_url", "github_issue_url VARCHAR(255)")
            add_column_if_missing("ai_fix_requests", "github_issue_state", "github_issue_state VARCHAR(30)")
            add_column_if_missing("ai_fix_requests", "github_issue_labels", "github_issue_labels TEXT")
            add_column_if_missing("ai_fix_requests", "github_issue_updated_at", "github_issue_updated_at DATETIME")
            add_column_if_missing("ai_fix_requests", "github_sync_error", "github_sync_error TEXT")

        if "users" in table_names:
            add_column_if_missing("users", "is_admin", "is_admin BOOLEAN DEFAULT 0 NOT NULL")
            add_column_if_missing("users", "email", "email VARCHAR(255)")
            add_column_if_missing(
                "users",
                "email_notifications_enabled",
                "email_notifications_enabled BOOLEAN DEFAULT 1 NOT NULL",
            )
            add_column_if_missing(
                "users",
                "notify_balletour_round_started",
                "notify_balletour_round_started BOOLEAN DEFAULT 1 NOT NULL",
            )
            add_column_if_missing(
                "users",
                "notify_balletour_round_finished",
                "notify_balletour_round_finished BOOLEAN DEFAULT 1 NOT NULL",
            )
            add_column_if_missing(
                "users",
                "notify_shanklife_round_started",
                "notify_shanklife_round_started BOOLEAN DEFAULT 1 NOT NULL",
            )
            add_column_if_missing(
                "users",
                "notify_shanklife_round_finished",
                "notify_shanklife_round_finished BOOLEAN DEFAULT 1 NOT NULL",
            )
            add_column_if_missing(
                "users",
                "notify_version_updates",
                "notify_version_updates BOOLEAN DEFAULT 1 NOT NULL",
            )
            add_column_if_missing(
                "users",
                "balletour_round_notification_player_ids",
                "balletour_round_notification_player_ids TEXT",
            )
            add_column_if_missing("users", "golfbox_username", "golfbox_username VARCHAR(255)")
            add_column_if_missing("users", "golfbox_password_token", "golfbox_password_token TEXT")
            add_column_if_missing("users", "golfbox_player_name", "golfbox_player_name VARCHAR(255)")
            add_column_if_missing("users", "golfbox_home_club_name", "golfbox_home_club_name VARCHAR(255)")
            add_column_if_missing("users", "golfbox_member_number", "golfbox_member_number VARCHAR(50)")
            add_column_if_missing("users", "golfbox_memberships_json", "golfbox_memberships_json TEXT")
            add_column_if_missing("users", "golfbox_credentials_updated_at", "golfbox_credentials_updated_at DATETIME")

            defaults_marker = Path(app.instance_path) / "email_notification_defaults_v2.lock"
            if not defaults_marker.exists():
                with db.engine.begin() as conn:
                    conn.execute(text("UPDATE users SET email_notifications_enabled = 1"))
                    conn.execute(text("UPDATE users SET notify_balletour_round_finished = 1"))
                    conn.execute(text("UPDATE users SET notify_version_updates = 1"))
                    conn.execute(text("UPDATE users SET balletour_round_notification_player_ids = NULL"))
                defaults_marker.parent.mkdir(parents=True, exist_ok=True)
                defaults_marker.write_text("Applied email notification defaults v2.\n", encoding="utf-8")

            migrate_golfbox_password_tokens()

        if "golfbox_recurring_bookings" in table_names:
            add_column_if_missing("golfbox_recurring_bookings", "last_run_at", "last_run_at DATETIME")
            add_column_if_missing("golfbox_recurring_bookings", "last_result_message", "last_result_message TEXT")
            add_column_if_missing("golfbox_recurring_bookings", "last_error_message", "last_error_message TEXT")
            add_column_if_missing("golfbox_recurring_bookings", "cancelled_at", "cancelled_at DATETIME")
            add_column_if_missing(
                "golfbox_recurring_bookings",
                "play_weeks_ahead",
                "play_weeks_ahead INTEGER DEFAULT 0 NOT NULL",
            )

        if "golfbox_watch_bookings" in table_names:
            add_column_if_missing("golfbox_watch_bookings", "booked_at", "booked_at DATETIME")
            add_column_if_missing("golfbox_watch_bookings", "booked_time", "booked_time VARCHAR(5)")
            add_column_if_missing("golfbox_watch_bookings", "cancelled_at", "cancelled_at DATETIME")

        if "golfbox_favorites" not in table_names and "users" in table_names:
            with db.engine.begin() as conn:
                conn.execute(text("""
                    CREATE TABLE golfbox_favorites (
                        id INTEGER NOT NULL PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        name VARCHAR(255) NOT NULL,
                        member_number VARCHAR(50) NOT NULL,
                        club_name VARCHAR(255) NOT NULL,
                        hcp VARCHAR(30),
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                        CONSTRAINT uq_golfbox_favorite_user_member UNIQUE (user_id, member_number),
                        FOREIGN KEY(user_id) REFERENCES users (id)
                    )
                """))

        if "rounds" in table_names:
            with db.engine.begin() as conn:
                conn.execute(text("UPDATE rounds SET play_format = :default WHERE play_format IS NULL OR play_format = ''"), {"default": STROKE_PLAY})


def ensure_round_play_format_corrections(app):
    with app.app_context():
        round_47 = Round.query.get(47)
        if round_47 and round_47.play_format != MATCHPLAY:
            round_47.play_format = MATCHPLAY
            db.session.commit()


def ensure_shanklife_club_options(app):
    required_clubs = [
        ("Driver", -30),
        ("3-wood", -20),
        ("5-wood", -10),
        ("2 hybrid", 0),
    ]
    with app.app_context():
        changed = False
        for name, sort_order in required_clubs:
            if Club.query.filter_by(name=name).first():
                continue
            db.session.add(Club(name=name, sort_order=sort_order))
            changed = True
        if changed:
            db.session.commit()


def ensure_course_data_corrections(app):
    with app.app_context():
        changed = False
        for course in Course.query.all():
            normalized_name = course.name.strip().lower().replace(" ", "")
            if normalized_name not in {"hagablå+gul", "hagabla+gul"}:
                continue
            hole = CourseHole.query.filter_by(course_id=course.id, hole_number=17).first()
            if hole and hole.par != 5:
                hole.par = 5
                changed = True
        if changed:
            db.session.commit()


def ensure_physical_hole_identities(app):
    with app.app_context():
        changed = False
        for course in Course.query.all():
            for hole in course.holes:
                inferred = infer_physical_hole_identity(course.name, hole.hole_number, course.hole_count)
                if not inferred:
                    continue
                if not (hole.physical_course_group or "").strip():
                    hole.physical_course_group = inferred["physical_course_group"]
                    changed = True
                if not (hole.physical_loop or "").strip():
                    hole.physical_loop = inferred["physical_loop"]
                    changed = True
                if not hole.physical_hole_number:
                    hole.physical_hole_number = inferred["physical_hole_number"]
                    changed = True
        if assign_physical_identities_from_loop_signatures(Course.query.all()):
            changed = True
        if changed:
            db.session.commit()



def app_access_for_user(user_id, slug):
    row = db.session.execute(text("""
        SELECT user_app_access.has_access, user_app_access.is_app_admin
        FROM user_app_access
        JOIN app_registry ON app_registry.id = user_app_access.app_id
        WHERE user_app_access.user_id = :user_id
          AND app_registry.slug = :slug
    """), {"user_id": user_id, "slug": slug}).mappings().first()
    return {
        "has_access": bool(row and row["has_access"]),
        "is_app_admin": bool(row and row["is_app_admin"]),
    }


def required_access_slug():
    host = (request.host or "").split(":", 1)[0].lower()
    endpoint = request.endpoint or ""
    if host == "app.shanklife.no":
        return "shanklife-app"
    if endpoint.startswith(("balletour.", "starttider.")) or request.path.startswith("/balletour"):
        return "balletour"
    return "shanklife-pro"


def access_denied_response(slug):
    if (request.endpoint or "").startswith("api."):
        return jsonify({
            "error": {
                "code": "forbidden",
                "message": f"Du har ikke tilgang til {slug}.",
            }
        }), 403
    return f"Du har ikke tilgang til {slug}.", 403



def seed_initial_user(app):
    with app.app_context():
        has_admin = User.query.filter_by(is_admin=True).first() is not None
        kristian_s = Player.query.filter_by(name="Kristian S").first()
        if not kristian_s:
            kristian_s = Player(name="Kristian S", default_hcp=0.0, gender="male")
            db.session.add(kristian_s)
            db.session.flush()

        duplicate = Player.query.filter_by(name="Kristian").first()
        if duplicate and duplicate.id != kristian_s.id:
            RoundPlayer.query.filter_by(player_id=duplicate.id).update(
                {"player_id": kristian_s.id, "player_name_snapshot": kristian_s.name}
            )
            db.session.delete(duplicate)

        user = (
            User.query.filter(db.func.lower(User.username) == "kristian").first()
            or User.query.filter_by(player_id=kristian_s.id).order_by(User.created_at.desc()).first()
        )
        if not user:
            user = User(
                username="kristian",
                password_hash=generate_password_hash("Kristian"),
                player_id=kristian_s.id,
                is_admin=not has_admin,
            )
            db.session.add(user)
            if user.is_admin:
                has_admin = True
        else:
            user.player_id = kristian_s.id
            if not has_admin:
                user.is_admin = True
                has_admin = True

        erik = Player.query.filter_by(name="Erik").first()
        if not erik:
            erik = Player(name="Erik", default_hcp=18.0, gender="male")
            db.session.add(erik)
            db.session.flush()

        erik_user = (
            User.query.filter(db.func.lower(User.username) == "erik").first()
            or User.query.filter_by(player_id=erik.id).order_by(User.created_at.desc()).first()
        )
        if not erik_user:
            erik_user = User(
                username="Erik",
                password_hash=generate_password_hash("Erik"),
                player_id=erik.id,
                is_admin=False,
            )
            db.session.add(erik_user)
        else:
            erik_user.player_id = erik.id

        db.session.commit()


def create_app():
    load_env_file()
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "shanklife-pro-local-dev-key")
    app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///shanklife_pro.db")
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["UPLOAD_FOLDER"] = "uploads"
    app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024
    app.config['TRACKMAN_MAP_TILE_URL'] = os.environ.get('TRACKMAN_MAP_TILE_URL', 'https://tile.openstreetmap.org/{z}/{x}/{y}.png')
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    # Flask uses this as the signature age limit. ProSessionInterface and the
    # server-side registry retain 180 days outside authenticated Svinglinje.
    from shanklife_security import ProSessionInterface
    app.session_interface = ProSessionInterface()
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=365)
    app.config["SESSION_REFRESH_EACH_REQUEST"] = True

    db.init_app(app)

    with app.app_context():
        db.create_all()

    ensure_schema_updates(app)
    ensure_round_play_format_corrections(app)
    ensure_shanklife_club_options(app)
    ensure_course_data_corrections(app)
    ensure_physical_hole_identities(app)
    seed_initial_user(app)
    from services.tour_context import migrate_legacy_tour_context
    with app.app_context():
        migrate_legacy_tour_context()

    @app.template_filter("datetime_local")
    def datetime_local(value):
        return format_server_datetime(value)

    @app.before_request
    def show_maintenance_page():
        if request.path.startswith("/static/"):
            return None
        if maintenance_file_path(app).exists() or (Path(app.instance_path) / "maintenance.lock").exists():
            return send_file(
                app.root_path + "/static/maintenance.html",
                mimetype="text/html",
                max_age=0,
            ), 503
        return None

    @app.before_request
    def load_current_user():
        user_id = session.get("user_id")
        g.current_user = User.query.get(user_id) if user_id else None
        if g.current_user:
            session.permanent = True

    @app.before_request
    def require_login_for_shanklife():
        endpoint = request.endpoint or ""
        public_endpoints = {
            "auth.login",
            "auth.accept_balletour_invitation",
            "auth.accept_shanklife_invitation",
            "web_manifest",
            "service_worker",
            "api.health",
            "api.login",
            "api.logout",
            "leaderboard.live_leaderboard",
            "leaderboard.live_leaderboard_partial",
            "leaderboard.leaderboard_player_modal",
            "static",
        }
        if endpoint in public_endpoints:
            return None
        if not g.get("current_user"):
            if endpoint.startswith("api."):
                return jsonify({"error": {"code": "unauthorized", "message": "Du må logge inn først."}}), 401
            return redirect(url_for("auth.login", next=request.path))
        slug = required_access_slug()
        shared_endpoints = {"main.index", "main.sports_start", "main.sports_insight", "main.sports_rounds", "main.sports_tour",
                            "profile.me", "profile.my_rounds", "profile.notification_settings", "profile.golfbox_settings",
                            "auth.change_password", "api.me", "api.bootstrap", "api.sports_overview", "api.sports_rounds"}
        round_endpoints = {"rounds.round_detail", "rounds.continue_round", "rounds.round_hole", "rounds.round_score",
                           "rounds.balletour_round_scorecard", "rounds.round_shot_map", "rounds.upload_round_hole_image",
                           "rounds.autosave_score", "rounds.autosave_score_stat"}
        if endpoint in round_endpoints:
            from services.sportsmode import product_access
            from services.tour_context import is_balletour_round
            round_obj = db.session.get(Round, request.view_args["round_id"])
            if round_obj is None:
                abort(404)
            key = "tour" if is_balletour_round(round_obj) else "shanklife"
            if not product_access(g.current_user)[key]:
                return access_denied_response("balletour" if key == "tour" else slug)
        elif endpoint.startswith("api.balletour_"):
            from services.sportsmode import product_access
            if not product_access(g.current_user)["tour"]:
                return access_denied_response("balletour")
        elif endpoint in shared_endpoints:
            from services.sportsmode import product_access
            if not any(product_access(g.current_user).values()):
                return access_denied_response(slug)
        elif not app_access_for_user(g.current_user.id, slug)["has_access"]:
            return access_denied_response(slug)
        return None

    @app.context_processor
    def inject_current_user():
        current_user = g.get("current_user")
        access = product_access(current_user)
        trackman_disconnected = False
        if current_user and access["shanklife"]:
            # Check presence for this user only; never load tokens into the
            # shared page context or contact TrackMan while rendering a page.
            trackman_disconnected = db.session.query(trackman_models.TrackManAccount.user_id).filter(
                trackman_models.TrackManAccount.user_id == current_user.id,
                trackman_models.TrackManAccount.credentials.isnot(None),
                trackman_models.TrackManAccount.credentials != "",
            ).first() is None
        return {
            "current_user": current_user,
            "sports_access": access,
            "current_user_trackman_disconnected": trackman_disconnected,
            "app_version": APP_VERSION,
            "balletour_series": get_balletour_series() if current_user else None,
            "current_user_is_balletour_player": is_balletour_player(current_user),
            "current_user_missing_balletour_email": (
                bool(current_user)
                and is_balletour_player(current_user)
                and not (current_user.email or "").strip()
            ),
            "play_format_label": play_format_label,
            "round_length_label": round_length_label,
            "matchplay_hole_result_label": matchplay_hole_result_label,
        }

    @app.get("/manifest.webmanifest")
    def web_manifest():
        host = (request.host or "").split(":", 1)[0].lower()
        profile = request.args.get("app", "").strip().lower()
        if profile == "balletour":
            name = "Shanklife Sportsmodus"
            short_name = "Shanklife"
            start_url = "/balletour/"
            scope = "/"
            icon_prefix = "shanklife"
            theme_color = "#182a41"
        else:
            name = "Shanklife Sportsmodus"
            short_name = "Shanklife"
            start_url = "/"
            scope = "/"
            icon_prefix = "shanklife"
            theme_color = "#182a41"
        response = jsonify({
            "id": start_url,
            "name": name,
            "short_name": short_name,
            "start_url": start_url,
            "scope": scope,
            "display": "standalone",
            "background_color": "#f5f7fb",
            "theme_color": theme_color,
            "icons": [
                {"src": f"/static/{icon_prefix}-icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                {"src": f"/static/{icon_prefix}-icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
            ],
        })
        response.mimetype = "application/manifest+json"
        return response

    @app.get("/sw.js")
    def service_worker():
        response = make_response(app.send_static_file("sw.js"))
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache"
        return response

    app.register_blueprint(main_bp)
    app.register_blueprint(players_bp)
    app.register_blueprint(courses_bp)
    app.register_blueprint(rounds_bp)
    app.register_blueprint(leaderboard_bp)
    app.register_blueprint(auth_bp)
    from services.shanklife_invitations import invitation_bp
    app.register_blueprint(invitation_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(series_bp)
    app.register_blueprint(stats_bp)
    app.register_blueprint(trackman_bp)
    app.register_blueprint(balletour_bp)
    app.register_blueprint(starttider_bp)
    app.register_blueprint(golfbox_scores_bp)
    app.register_blueprint(api_bp)

    from shanklife_security import revalidate_shared_sessions
    with app.app_context():
        app.config["SHANKLIFE_DB_PATH"] = db.engine.url.database
    revalidate_shared_sessions(app, None, identity_key='user_id')
    from shanklife_security import install_security
    install_security(app, native_json_prefixes=("/api/v1/",))
    return app


app = create_app()

if __name__ == "__main__":
    debug_enabled = os.environ.get("SHANKLIFE_DEBUG", "").lower() in ("1", "true", "yes")
    app.run(host="127.0.0.1", port=5055, debug=False, use_reloader=False)
