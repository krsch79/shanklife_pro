import os
import tempfile
import unittest
from io import BytesIO
from unittest.mock import patch

from werkzeug.security import generate_password_hash


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.previous_database_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = f"sqlite:///{self.tmpdir.name}/test.db"

        from app import create_app
        from extensions import db
        from models import Club, Course, CourseHole, CourseTee, CourseTeeLength, CourseTeeRating, Player, PlayerHoleDefaultClub, Round, RoundPlayer, ScoreEntry, Series, SeriesPlayer, User

        self.app = create_app()
        self.app.config["TESTING"] = True
        self.db = db
        self.Club = Club
        self.Course = Course
        self.CourseHole = CourseHole
        self.CourseTee = CourseTee
        self.CourseTeeLength = CourseTeeLength
        self.CourseTeeRating = CourseTeeRating
        self.Player = Player
        self.PlayerHoleDefaultClub = PlayerHoleDefaultClub
        self.Round = Round
        self.RoundPlayer = RoundPlayer
        self.ScoreEntry = ScoreEntry
        self.Series = Series
        self.SeriesPlayer = SeriesPlayer
        self.User = User

        with self.app.app_context():
            player = Player(name="API Testspiller", default_hcp=12.3, gender="male")
            db.session.add(player)
            db.session.flush()
            user = User(
                username="api@example.com",
                password_hash=generate_password_hash("hemmelig"),
                player_id=player.id,
                email=None,
            )
            db.session.add(user)
            db.session.flush()
            db.session.execute(db.text(
                "CREATE TABLE IF NOT EXISTS app_registry ("
                "id INTEGER PRIMARY KEY, slug VARCHAR(80) NOT NULL UNIQUE)"
            ))
            db.session.execute(db.text(
                "CREATE TABLE IF NOT EXISTS user_app_access ("
                "user_id INTEGER NOT NULL, app_id INTEGER NOT NULL, "
                "has_access BOOLEAN NOT NULL DEFAULT 0, is_app_admin BOOLEAN NOT NULL DEFAULT 0, "
                "PRIMARY KEY (user_id, app_id))"
            ))
            db.session.execute(
                db.text("INSERT OR IGNORE INTO app_registry (id, slug) VALUES (1, 'shanklife-pro')")
            )
            db.session.execute(
                db.text(
                    "INSERT OR REPLACE INTO user_app_access "
                    "(user_id, app_id, has_access, is_app_admin) VALUES (:user_id, 1, 1, 0)"
                ),
                {"user_id": user.id},
            )
            db.session.commit()

        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()
        if self.previous_database_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self.previous_database_url

    def test_coach_directory_is_pro_only_and_does_not_expose_login(self):
        url = "/api/v1/coach/players"
        self.assertEqual(self.client.get(url).status_code, 401)
        self._login()
        rows = self.client.get(url).get_json()["players"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(rows[0]), {"name", "id", "isMe"})
        self.assertEqual(rows[0]["name"], "API Testspiller")
        self.assertTrue(rows[0]["isMe"])
        self.assertEqual(self.client.get(url).get_json()["players"], rows)
        self.assertIn(b"https://pro.shanklife.no/coach", self.client.get("/", follow_redirects=True).data)

    def test_coach_365_day_session_is_fixed_and_revocable(self):
        import time
        self.app.config["SECURITY_STATE_DB"] = self.tmpdir.name + "/sessions.sqlite"
        self._login()
        cookie_name = self.app.config["SESSION_COOKIE_NAME"]
        registry = self.app.extensions["shanklife_security"]
        before = time.time()
        response = self.client.get("/api/v1/coach/players")
        self.assertEqual(response.status_code, 200)
        cookie = self.client.get_cookie(cookie_name)
        deadline = cookie.expires.timestamp()
        self.assertAlmostEqual(deadline, before + 365 * 86400, delta=3)
        with registry.connect() as conn:
            sid, expires = conn.execute("SELECT key,expires FROM security_state WHERE kind='login'").fetchone()
        self.assertEqual(deadline, expires)
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 200)
        self.assertEqual(self.client.get_cookie(cookie_name).expires.timestamp(), deadline)
        self.client.post("/api/v1/auth/logout", json={})
        self.assertIsNone(registry.get("login", sid))
        self.client.set_cookie(cookie_name, cookie.value)
        self.assertEqual(self.client.get("/api/v1/coach/players").status_code, 401)
        self.assertIsNone(registry.get("login", sid))

    def test_health_is_public(self):
        response = self.client.get("/api/v1/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")

    def test_me_requires_login_with_json_error(self):
        response = self.client.get("/api/v1/auth/me")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.get_json()["error"]["code"], "unauthorized")

    def test_login_and_bootstrap(self):
        login_response = self.client.post(
            "/api/v1/auth/login",
            json={"username": "api@example.com", "password": "hemmelig"},
        )

        self.assertEqual(login_response.status_code, 200)
        self.assertEqual(login_response.get_json()["user"]["username"], "api@example.com")

        bootstrap_response = self.client.get("/api/v1/bootstrap")
        payload = bootstrap_response.get_json()

        self.assertEqual(bootstrap_response.status_code, 200)
        self.assertEqual(payload["user"]["player"]["name"], "API Testspiller")
        self.assertEqual([product["id"] for product in payload["products"]], ["shanklife", "balletour"])

    def _login(self):
        response = self.client.post(
            "/api/v1/auth/login",
            json={"username": "api@example.com", "password": "hemmelig"},
        )
        self.assertEqual(response.status_code, 200)

    def _create_balletour_data(self):
        with self.app.app_context():
            player = self.Player.query.filter_by(name="API Testspiller").first()
            course = self.Course(name="Balletour Testbane", hole_count=2)
            self.db.session.add(course)
            self.db.session.flush()
            self.db.session.add_all([
                self.CourseHole(course_id=course.id, hole_number=1, par=3, stroke_index=1),
                self.CourseHole(course_id=course.id, hole_number=2, par=4, stroke_index=2),
            ])
            self.db.session.flush()
            tee = self.CourseTee(course_id=course.id, name="Gul", display_order=1)
            series = self.Series(name="Balletour", course_id=course.id, min_qualifying_rounds=1)
            self.db.session.add_all([tee, series])
            self.db.session.flush()
            holes = self.CourseHole.query.filter_by(course_id=course.id).order_by(self.CourseHole.hole_number).all()
            self.db.session.add_all([
                self.CourseTeeLength(tee_id=tee.id, hole_id=holes[0].id, hole_number=1, length_meters=125),
                self.CourseTeeLength(tee_id=tee.id, hole_id=holes[1].id, hole_number=2, length_meters=240),
            ])
            if not self.Club.query.filter_by(name="J7").first():
                self.db.session.add(self.Club(name="J7", sort_order=7))
            if not self.Club.query.filter_by(name="Driver").first():
                self.db.session.add(self.Club(name="Driver", sort_order=1))
            self.db.session.flush()
            self.db.session.add(self.SeriesPlayer(series_id=series.id, player_id=player.id, display_order=1))
            self.db.session.execute(self.db.text("INSERT OR IGNORE INTO app_registry (id, slug) VALUES (2, 'balletour')"))
            user = self.User.query.filter_by(player_id=player.id).first()
            self.db.session.execute(self.db.text("INSERT OR REPLACE INTO user_app_access (user_id, app_id, has_access, is_app_admin) VALUES (:id, 2, 1, 0)"), {"id": user.id})
            round_obj = self.Round(course_id=course.id, status="finished")
            self.db.session.add(round_obj)
            self.db.session.flush()
            round_player = self.RoundPlayer(
                round_id=round_obj.id,
                player_id=player.id,
                selected_tee_id=tee.id,
                player_name_snapshot=player.name,
                hcp_for_round=player.default_hcp,
                tracks_stats=True,
            )
            self.db.session.add(round_player)
            self.db.session.flush()
            self.db.session.add_all([
                self.ScoreEntry(round_id=round_obj.id, round_player_id=round_player.id, hole_number=1, strokes=3),
                self.ScoreEntry(round_id=round_obj.id, round_player_id=round_player.id, hole_number=2, strokes=5),
            ])
            self.db.session.commit()
            return round_obj.id, player.id, tee.id

    def _create_shanklife_course_data(self):
        with self.app.app_context():
            player = self.Player.query.filter_by(name="API Testspiller").first()
            course = self.Course(name="Native Shanklife Testbane", hole_count=9)
            self.db.session.add(course)
            self.db.session.flush()
            holes = [
                self.CourseHole(
                    course_id=course.id,
                    hole_number=number,
                    par=3 if number % 3 == 0 else 4,
                    stroke_index=number,
                )
                for number in range(1, 10)
            ]
            self.db.session.add_all(holes)
            self.db.session.flush()
            tee = self.CourseTee(course_id=course.id, name="Gul", display_order=1)
            self.db.session.add(tee)
            self.db.session.flush()
            self.db.session.add_all([
                self.CourseTeeLength(
                    tee_id=tee.id,
                    hole_id=hole.id,
                    hole_number=hole.hole_number,
                    length_meters=145 if hole.par == 3 else 330,
                )
                for hole in holes
            ])
            self.db.session.commit()
            return course.id, player.id, tee.id

    def _create_shanklife_eighteen_hole_course_data(self):
        with self.app.app_context():
            player = self.Player.query.filter_by(name="API Testspiller").first()
            course = self.Course(name="Hauger API Testbane", hole_count=18)
            self.db.session.add(course)
            self.db.session.flush()
            holes = [
                self.CourseHole(
                    course_id=course.id,
                    hole_number=number,
                    par=3 if number in (3, 8, 12, 16) else 4,
                    stroke_index=number,
                )
                for number in range(1, 19)
            ]
            self.db.session.add_all(holes)
            self.db.session.flush()
            tee = self.CourseTee(course_id=course.id, name="58", display_order=1)
            self.db.session.add(tee)
            self.db.session.flush()
            self.db.session.add_all([
                self.CourseTeeLength(
                    tee_id=tee.id,
                    hole_id=hole.id,
                    hole_number=hole.hole_number,
                    length_meters=150 + hole.hole_number * 10,
                )
                for hole in holes
            ])
            self.db.session.commit()
            return course.id, player.id, tee.id

    def test_shanklife_can_create_back_nine_round(self):
        course_id, player_id, tee_id = self._create_shanklife_eighteen_hole_course_data()
        self._login()

        with patch("routes.api._send_shanklife_round_started_mail"):
            response = self.client.post(
                "/api/v1/shanklife/rounds",
                json={
                    "course_id": course_id,
                    "played_hole_count": 9,
                    "starting_hole_number": 10,
                    "players": [{
                        "player_id": player_id,
                        "hcp": 12.3,
                        "tee_id": tee_id,
                        "tracks_stats": True,
                    }],
                },
            )

        self.assertEqual(response.status_code, 201)
        payload = response.get_json()
        self.assertEqual(payload["starting_hole_number"], 10)
        self.assertEqual(payload["round_length_label"], "Siste 9")
        self.assertEqual(payload["hole_numbers"], list(range(10, 19)))
        self.assertEqual(
            [score["hole_number"] for score in payload["players"][0]["scores"]],
            list(range(10, 19)),
        )

        with self.app.app_context():
            round_obj = self.Round.query.get(payload["id"])
            self.assertEqual(round_obj.played_hole_count, 9)
            self.assertEqual(round_obj.starting_hole_number, 10)
            self.assertEqual(
                [entry.hole_number for entry in round_obj.round_players[0].score_entries],
                list(range(10, 19)),
            )

    def test_shanklife_rejects_invalid_start_hole(self):
        course_id, player_id, tee_id = self._create_shanklife_eighteen_hole_course_data()
        self._login()

        response = self.client.post(
            "/api/v1/shanklife/rounds",
            json={
                "course_id": course_id,
                "played_hole_count": 9,
                "starting_hole_number": 5,
                "players": [{
                    "player_id": player_id,
                    "hcp": 12.3,
                    "tee_id": tee_id,
                    "tracks_stats": True,
                }],
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("start-hull", response.get_json()["error"]["message"])

    def test_web_new_round_back_nine_starts_on_hole_ten(self):
        course_id, player_id, tee_id = self._create_shanklife_eighteen_hole_course_data()
        self._login()

        with patch("routes.rounds._send_shanklife_round_started_mail"):
            response = self.client.post(
                "/rounds/new",
                data={
                    "course_id": str(course_id),
                    "play_format": "stroke_play",
                    "round_hole_selection": "back_9",
                    "player_slot_1": str(player_id),
                    "hcp_existing_1": "12,3",
                    "tee_existing_1": str(tee_id),
                    "track_stats_1": "1",
                },
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)
        self.assertRegex(response.headers["Location"], r"/rounds/\d+/hole/10$")
        with self.app.app_context():
            round_obj = self.Round.query.order_by(self.Round.id.desc()).first()
            self.assertEqual(round_obj.played_hole_count, 9)
            self.assertEqual(round_obj.starting_hole_number, 10)

    def test_shanklife_round_started_mail_is_sent_without_local_simulator_header(self):
        course_id, player_id, tee_id = self._create_shanklife_course_data()
        self._login()

        with patch("routes.api._send_shanklife_round_started_mail") as send_started_mail:
            response = self.client.post(
                "/api/v1/shanklife/rounds",
                json={
                    "course_id": course_id,
                    "played_hole_count": 9,
                    "players": [{
                        "player_id": player_id,
                        "hcp": 12.3,
                        "tee_id": tee_id,
                        "tracks_stats": True,
                    }],
                },
            )

        self.assertEqual(response.status_code, 201)
        send_started_mail.assert_called_once()

    def test_shanklife_round_started_mail_is_suppressed_for_local_simulator_header(self):
        course_id, player_id, tee_id = self._create_shanklife_course_data()
        self._login()

        with patch("routes.api._send_shanklife_round_started_mail") as send_started_mail:
            response = self.client.post(
                "/api/v1/shanklife/rounds",
                headers={"X-Shanklife-Local-Client": "ios-debug-simulator"},
                json={
                    "course_id": course_id,
                    "played_hole_count": 9,
                    "players": [{
                        "player_id": player_id,
                        "hcp": 12.3,
                        "tee_id": tee_id,
                        "tracks_stats": True,
                    }],
                },
            )

        self.assertEqual(response.status_code, 201)
        send_started_mail.assert_not_called()

    def test_balletour_round_started_mail_is_sent_without_local_simulator_header(self):
        _, player_id, tee_id = self._create_balletour_data()
        self._login()

        with (
            patch("routes.api.fetch_bekkestua_weather", return_value={}),
            patch("routes.api._send_balletour_round_started_mail") as send_started_mail,
        ):
            response = self.client.post(
                "/api/v1/balletour/rounds",
                json={"players": [{"player_id": player_id, "hcp": 12.3, "tee_id": tee_id}]},
            )

        self.assertEqual(response.status_code, 201)
        send_started_mail.assert_called_once()

    def test_balletour_round_started_mail_is_suppressed_for_local_simulator_header(self):
        _, player_id, tee_id = self._create_balletour_data()
        self._login()

        with (
            patch("routes.api.fetch_bekkestua_weather", return_value={}),
            patch("routes.api._send_balletour_round_started_mail") as send_started_mail,
        ):
            response = self.client.post(
                "/api/v1/balletour/rounds",
                headers={"X-Shanklife-Local-Client": "ios-debug-simulator"},
                json={"players": [{"player_id": player_id, "hcp": 12.3, "tee_id": tee_id}]},
            )

        self.assertEqual(response.status_code, 201)
        send_started_mail.assert_not_called()

    def test_balletour_overview_requires_balletour_membership(self):
        self._login()

        response = self.client.get("/api/v1/balletour/overview")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json()["error"]["code"], "forbidden")

    def test_balletour_native_endpoints(self):
        round_id, player_id, tee_id = self._create_balletour_data()
        self._login()

        overview = self.client.get("/api/v1/balletour/overview")
        rounds = self.client.get("/api/v1/balletour/rounds")
        me = self.client.get("/api/v1/balletour/me")
        detail = self.client.get(f"/api/v1/balletour/rounds/{round_id}")
        player_summary = self.client.get(f"/api/v1/balletour/players/{player_id}/summary")

        self.assertEqual(overview.status_code, 200)
        self.assertEqual(overview.get_json()["leaderboard"][0]["player_name"], "API Testspiller")
        self.assertEqual(rounds.status_code, 200)
        self.assertEqual(rounds.get_json()["rounds"][0]["id"], round_id)
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.get_json()["player"]["id"], player_id)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.get_json()["players"][0]["scores"][1]["strokes"], 5)
        self.assertEqual(player_summary.status_code, 200)
        self.assertEqual(player_summary.get_json()["finished_rounds"], 1)

    def test_balletour_round_detail_includes_default_tee_club(self):
        _, player_id, tee_id = self._create_balletour_data()
        self._login()

        with self.app.app_context():
            course = self.Course.query.filter_by(name="Balletour Testbane").first()
            club = self.Club.query.filter_by(name="J7").first()
            club_id = club.id
            self.db.session.add(self.PlayerHoleDefaultClub(
                player_id=player_id,
                course_id=course.id,
                hole_number=1,
                club_id=club_id,
            ))
            self.db.session.commit()

        with patch("routes.api.fetch_bekkestua_weather", return_value={}):
            create_response = self.client.post(
                "/api/v1/balletour/rounds",
                json={"players": [{"player_id": player_id, "hcp": 12.3, "tee_id": tee_id}]},
            )

        self.assertEqual(create_response.status_code, 201)
        round_id = create_response.get_json()["id"]

        detail = self.client.get(f"/api/v1/balletour/rounds/{round_id}")

        self.assertEqual(detail.status_code, 200)
        first_score = detail.get_json()["players"][0]["scores"][0]
        self.assertIsNone(first_score["tee_club_id"])
        self.assertEqual(first_score["default_tee_club_id"], club_id)

    def test_balletour_round_can_be_created_scored_and_finished_from_api(self):
        _, player_id, tee_id = self._create_balletour_data()
        self._login()

        setup = self.client.get("/api/v1/balletour/round-setup")
        self.assertEqual(setup.status_code, 200)
        clubs = setup.get_json()["clubs"]
        self.assertGreaterEqual(len(clubs), 1)
        first_club_id = clubs[0]["id"]
        second_club_id = clubs[1]["id"] if len(clubs) > 1 else first_club_id

        create_response = self.client.post(
            "/api/v1/balletour/rounds",
            json={"players": [{"player_id": player_id, "hcp": 12.3, "tee_id": tee_id}]},
        )
        self.assertEqual(create_response.status_code, 201)
        round_id = create_response.get_json()["id"]
        round_player_id = create_response.get_json()["players"][0]["round_player_id"]

        hole_1 = self.client.put(
            f"/api/v1/balletour/rounds/{round_id}/holes/1",
            json={
                "players": [{
                    "round_player_id": round_player_id,
                    "strokes": 3,
                    "tee_club_id": first_club_id,
                    "drive_distance_m": 125,
                    "green": {"status": "hit", "directions": ["pin"]},
                    "putts": 2,
                    "last_putt_distance_m": 0.5,
                }]
            },
        )
        self.assertEqual(hole_1.status_code, 200)

        hole_2 = self.client.put(
            f"/api/v1/balletour/rounds/{round_id}/holes/2",
            json={
                "players": [{
                    "round_player_id": round_player_id,
                    "strokes": 5,
                    "tee_club_id": second_club_id,
                    "drive_distance_m": 220,
                    "fairway_result": "right",
                    "putts": 2,
                    "last_putt_distance_m": 1.2,
                }]
            },
        )
        self.assertEqual(hole_2.status_code, 200)

        finish = self.client.post(f"/api/v1/balletour/rounds/{round_id}/finish")
        self.assertEqual(finish.status_code, 200)
        self.assertEqual(finish.get_json()["status"], "finished")

        stats = self.client.get("/api/v1/balletour/stats")
        all_stats = self.client.get("/api/v1/balletour/stats/all")
        self.assertEqual(stats.status_code, 200)
        self.assertEqual(stats.get_json()["stats"]["completed_round_count"], 2)
        self.assertEqual(all_stats.status_code, 200)
        self.assertGreaterEqual(len(all_stats.get_json()["rows"]), 1)

    def test_shanklife_course_and_round_can_be_created_scored_and_finished_from_api(self):
        self._login()
        with self.app.app_context():
            player = self.Player.query.filter_by(name="API Testspiller").first()
            if not self.Club.query.filter_by(name="Driver").first():
                self.db.session.add(self.Club(name="Driver", sort_order=1))
            self.db.session.commit()
            player_id = player.id

        holes = [
            {"hole_number": number, "par": 3 if number % 3 == 0 else 4, "stroke_index": number}
            for number in range(1, 10)
        ]
        lengths = {str(number): 145 if number % 3 == 0 else 330 for number in range(1, 10)}
        course_response = self.client.post(
            "/api/v1/shanklife/courses",
            json={
                "name": "Native Shanklife Testbane",
                "hole_count": 9,
                "holes": holes,
                "tees": [{"name": "Gul", "lengths": lengths}],
            },
        )
        self.assertEqual(course_response.status_code, 201)
        course_payload = course_response.get_json()
        tee_id = course_payload["tees"][0]["id"]

        setup = self.client.get("/api/v1/shanklife/setup")
        self.assertEqual(setup.status_code, 200)
        setup_payload = setup.get_json()
        native_course = next(course for course in setup_payload["courses"] if course["id"] == course_payload["id"])
        self.assertIn("score_options", native_course["holes"][0])
        club_id = setup_payload["clubs"][0]["id"]

        create_response = self.client.post(
            "/api/v1/shanklife/rounds",
            json={
                "course_id": course_payload["id"],
                "played_hole_count": 9,
                "players": [{
                    "player_id": player_id,
                    "hcp": 12.3,
                    "tee_id": tee_id,
                    "tracks_stats": True,
                }],
            },
        )
        self.assertEqual(create_response.status_code, 201)
        round_payload = create_response.get_json()
        round_id = round_payload["id"]
        round_player_id = round_payload["players"][0]["round_player_id"]

        for hole in holes:
            hole_number = hole["hole_number"]
            score_response = self.client.put(
                f"/api/v1/shanklife/rounds/{round_id}/holes/{hole_number}",
                json={
                    "players": [{
                        "round_player_id": round_player_id,
                        "strokes": hole["par"],
                        "tee_club_id": club_id,
                        "drive_distance_m": lengths[str(hole_number)],
                        "green": {"status": "hit", "directions": ["pin"]},
                        "fairway_result": "hit",
                        "putts": 2,
                        "last_putt_distance_m": 1.0,
                    }]
                },
            )
            self.assertEqual(score_response.status_code, 200)

        finish = self.client.post(f"/api/v1/shanklife/rounds/{round_id}/finish")
        self.assertEqual(finish.status_code, 200)
        self.assertEqual(finish.get_json()["status"], "finished")

        rounds = self.client.get("/api/v1/shanklife/rounds?status=finished")
        self.assertEqual(rounds.status_code, 200)
        self.assertEqual(rounds.get_json()["rounds"][0]["id"], round_id)

    def test_shanklife_course_import_returns_native_draft_with_slope(self):
        self._login()

        score_data = {
            "course_name": "Importert Testbane",
            "hole_count": 9,
            "holes": [
                {"hole_number": number, "par": 3 if number % 3 == 0 else 4, "stroke_index": number}
                for number in range(1, 10)
            ],
            "tees": [{
                "index": 1,
                "name": "Gul",
                "lengths": {number: 145 if number % 3 == 0 else 330 for number in range(1, 10)},
                "ratings": {
                    "male": {"slope": "", "course_rating": ""},
                    "female": {"slope": "", "course_rating": ""},
                },
            }],
        }
        slope_data = {
            "ratings": [{
                "tee_name": "Gul",
                "male_slope": 124,
                "male_course_rating": 68.4,
                "female_slope": "",
                "female_course_rating": "",
            }]
        }

        with (
            patch("routes.api.analyze_scorecard_with_openai", return_value=score_data),
            patch("routes.api.analyze_slope_table_with_openai", return_value=slope_data),
        ):
            response = self.client.post(
                "/api/v1/shanklife/courses/import",
                data={
                    "scorecard_image": (BytesIO(b"scorecard"), "scorecard.jpg"),
                    "slope_table_image": (BytesIO(b"slope"), "slope.jpg"),
                },
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["course_name"], "Importert Testbane")
        self.assertTrue(payload["slope_imported"])
        self.assertEqual(payload["tees"][0]["ratings"]["male"]["slope"], 124)


if __name__ == "__main__":
    unittest.main()
