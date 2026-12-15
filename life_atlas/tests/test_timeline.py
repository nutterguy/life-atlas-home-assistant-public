"""Cross-edition timeline contract, using only a disposable archive."""

import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import timeline


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript((Path(__file__).parents[1] / "schema.sql").read_text())
        self.db.executemany(
            "INSERT INTO events(id,title,start_date,end_date,importance) VALUES(?, 'Synthetic', ?, ?, ?)",
            [(i, "2024-02-29", "2024-02-29", "major" if i % 2 else "medium") for i in range(1, 415)]
            + [(415, "2023-12-01", "2024-02-01", "major"), (416, "2024-03-01", None, "major")])
        self.db.commit()

    def test_pages_match_snapshot(self):
        ids = []
        cursor = ""
        while True:
            result = timeline.page(self.db, "limit=23" + cursor)
            self.assertLessEqual(len(result["events"]), 23)
            ids.extend(row["id"] for row in result["events"])
            if not result["next_cursor"]:
                break
            cursor = "&cursor=" + result["next_cursor"]
            self.assertLess(len(ids), 416)
        with patch.object(app, "connect", return_value=self.db):
            short = app.snapshot(summary=True)
        self.assertLessEqual(len(short["events"]), 15)
        self.assertEqual(short["category_counts"], [["Life", 416]])
        self.assertEqual(short["event_count"], len(ids))
        self.assertEqual(ids, [416, *range(414, 0, -1), 415])

    def test_snapshot_parity(self):
        events = timeline.page(self.db, "limit=5")["events"]
        with patch.object(app, "connect", return_value=self.db):
            snapshot = app.snapshot()
        by_id = {e["id"]: e for e in snapshot["events"]}
        self.assertEqual(len(by_id), 416)
        for event in events:
            self.assertEqual(by_id[event["id"]], event)

    def test_filter_overlap_and_empty(self):
        self.db.execute("UPDATE events SET category='Travel' WHERE id=415")
        query = "start=2024-02-01&end=2024-02-29&limit=1&category=Travel&status=confirmed&importance=major"
        result = timeline.page(self.db, query)
        self.assertEqual([e["id"] for e in result["events"]], [415])
        self.assertIsNone(result["next_cursor"])
        self.assertEqual(timeline.page(self.db, "start=2024-04-01&end=2024-04-30")["events"], [])

    def test_cursor_survives_insert_and_delete(self):
        first = timeline.page(self.db, "limit=2")
        self.db.execute("DELETE FROM events WHERE id=414")
        self.db.execute("INSERT INTO events(title,start_date) VALUES('Synthetic','2025-01-01')")
        second = timeline.page(self.db, "limit=2&cursor=" + first["next_cursor"])
        self.assertEqual([e["id"] for e in second["events"]], [413, 412])

    def test_invalid_queries(self):
        for query in ("limit=0", "limit=201", "limit=1&limit=2", "start=2023-02-29",
                      "start=2024-03-01&end=2024-02-29", "cursor=bad", "cursor=2024-02-29:9223372036854775808"):
            with self.subTest(query=query), self.assertRaises(ValueError):
                timeline.page(self.db, query)
