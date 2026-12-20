"""Provision the separate competition once, preserving original series and rounds."""
import sqlite3
import sys
from pathlib import Path


def provision(conn):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        original, = conn.execute(
            "SELECT id, course_id, min_qualifying_rounds FROM series WHERE lower(name)='balletour'"
        ).fetchall()
        source, course, minimum = original
        roster = "SELECT player_id, display_order FROM series_players WHERE series_id=? ORDER BY player_id"
        players = conn.execute(roster, (source,)).fetchall()
        if not players:
            raise ValueError("Empty BalleTour roster")
        conn.execute("""
            INSERT INTO series (name, course_id, min_qualifying_rounds, created_at)
            SELECT 'BalleTour 2027', ?, ?, datetime('now','localtime')
            WHERE NOT EXISTS (SELECT 1 FROM series WHERE lower(name)='balletour 2027')
        """, (course, minimum))
        created = conn.execute("SELECT changes()").fetchone()[0]
        target, = conn.execute(
            "SELECT id, course_id, min_qualifying_rounds FROM series WHERE lower(name)='balletour 2027'"
        ).fetchall()
        if created:
            conn.executemany(
                "INSERT INTO series_players (series_id, player_id, display_order) VALUES (?,?,?)",
                [(target[0], *row) for row in players],
            )
        if target[1:] != original[1:] or conn.execute(roster, (target[0],)).fetchall() != players:
            raise ValueError("Unexpected 2027 configuration, refusing to overwrite it")
        return target[0], len(players), minimum


if __name__ == "__main__":
    database = Path(sys.argv[1]).resolve(strict=True)
    connection = sqlite3.connect(database.as_uri() + "?mode=rw", uri=True)
    connection.execute("PRAGMA foreign_keys=ON")
    print("2027 series, players, minimum:", provision(connection))
