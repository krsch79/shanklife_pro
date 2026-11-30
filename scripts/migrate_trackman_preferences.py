#!/usr/bin/env python3
"""Create the app-owned preference table once before starting web workers.

Existing users/archives are untouched. A missing row means English.
"""
import argparse
import sqlite3
from pathlib import Path


def migrate(path):
    path=Path(path).resolve()
    connection=sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=30)
    try:
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('BEGIN IMMEDIATE')
        assert connection.execute("SELECT 1 FROM sqlite_master WHERE name='users' AND type='table'").fetchone(), 'Wrong database'
        connection.execute("""CREATE TABLE IF NOT EXISTS trackman_preferences (
            user_id INTEGER NOT NULL PRIMARY KEY REFERENCES users(id),
            field_language VARCHAR(2) DEFAULT 'en' NOT NULL,
            CONSTRAINT ck_trackman_field_language CHECK (field_language IN ('en','nb'))
        )""")
        columns=connection.execute('PRAGMA table_info(trackman_preferences)').fetchall()
        assert [(row[1],row[3],row[5]) for row in columns]==[('user_id',1,1),('field_language',1,0)], 'Unexpected preference schema'
        assert connection.execute('PRAGMA foreign_key_check(trackman_preferences)').fetchall()==[]
        connection.commit()
    except BaseException:
        connection.rollback();raise
    finally:connection.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--database',type=Path,required=True)
    migrate(parser.parse_args().database)
    print('TrackMan preference schema ready; English is the default; existing data untouched.')
