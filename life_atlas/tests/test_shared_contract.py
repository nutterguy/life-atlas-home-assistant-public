"""Portable contract checks. The same suite runs on all three platforms."""
import hashlib
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT if (ROOT / 'schema.sql').is_file() else ROOT / 'app/src/main/python'
sys.path.insert(0, str(SOURCE))
import atlas_core as core

SCHEMA = (SOURCE / "schema.sql").read_text(encoding="utf-8")


class SharedContractTests(unittest.TestCase):
    def test_schema_revision(self):
        self.assertEqual(hashlib.sha256(SCHEMA.encode()).hexdigest(),
                         '50956ef1ab966d808b93c9cd50ee3b831ad319563993ee446b1521d54502ec6d', "Coordinate schema changes across editions")

    def test_migration_and_replay(self):
        with closing(sqlite3.connect(":memory:")) as con:
            con.execute("PRAGMA foreign_keys=ON")
            con.executescript(SCHEMA)
            con.execute("PRAGMA user_version=1")
            con.execute("INSERT INTO events(title,start_date,status,confidence) VALUES('Rain','2024-02-29','booked',0.25)")
            for _ in range(2):
                core.migrate(con, schema_sql=SCHEMA)
                self.assertEqual(con.execute("PRAGMA application_id").fetchone(), (0x4C41544C,))
                self.assertEqual(con.execute("PRAGMA user_version").fetchone(), (2,))
                self.assertEqual(con.execute("SELECT title,end_date,status,confidence,memory,date_precision,notable_score FROM events").fetchall(),
                                 [('Rain','2024-02-29','booked',0.25,'','day',0.5)])
                self.assertFalse(con.execute("PRAGMA foreign_key_check").fetchall())

    def test_no_downgrade(self):
        with closing(sqlite3.connect(":memory:")) as con:
            con.execute("PRAGMA user_version=999")
            with self.assertRaises(ValueError):
                core.migrate(con, schema_sql=SCHEMA)
            self.assertFalse(con.execute("SELECT 1 FROM sqlite_schema").fetchall())

    def test_event_rules(self):
        for extra in [dict(status="maybe"), dict(confidence=float('nan')),
                      dict(end_date="2024-02-28"), dict(importance="urgent")]:
            with self.assertRaises(ValueError):
                core.validate_event_values(dict(title="Trip", start_date="2024-02-29", **extra))

    def test_calendar_dates_use_the_same_format_in_all_editions(self):
        valid = dict(title="Fixture", start_date="2024-02-29")
        self.assertEqual(core.validate_event_values(valid)[1:3], ("2024-02-29", "2024-02-29"))
        for field in ("start_date", "end_date"):
            for value in ("20261225", "2026-W52-5", "2026-02-29", "2026-1-1"):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    core.validate_event_values({**valid, field: value})
