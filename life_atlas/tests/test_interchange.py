import hashlib
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path

import app
from interchange import DB, MEMBER, export_zip, restore_zip


class TransferTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src, self.dst = self.root / "source", self.root / "destination"
        self.archive = self.root / "transfer.zip"
        self.photo = b"synthetic-photo"
        digest = hashlib.sha256(self.photo).hexdigest()
        self.name = f"media/{digest[:2]}/{digest}.webp"
        for folder in (self.src, self.dst):
            folder.mkdir()
            with closing(sqlite3.connect(folder / DB)) as db, db:
                db.executescript(Path(app.__file__).with_name("schema.sql").read_text(encoding="utf-8"))
                app.migrate(db)
                db.execute("INSERT INTO events(title,start_date) VALUES(?, '2024-02-29')", (folder.name,))
                if folder == self.src:
                    db.execute("INSERT INTO media(local_path,sha256) VALUES (?,?)", (self.name, digest))
                    path = folder / self.name
                    path.parent.mkdir(parents=True)
                    path.write_bytes(self.photo)
                    (folder / "connectors.sqlite3").write_bytes(b"private")
                    (folder / "media" / "unused").write_bytes(b"unused")
        export_zip(self.src, self.archive)

    def title(self):
        with closing(sqlite3.connect(self.dst / DB)) as db:
            return db.execute("SELECT title FROM events").fetchone()[0]

    def test_roundtrip(self):
        with zipfile.ZipFile(self.archive) as z:
            self.assertEqual(set(z.namelist()), {MEMBER, "data/" + self.name})
        recovery = restore_zip(self.dst, self.archive)
        self.assertEqual(self.title(), "source")
        self.assertEqual((self.dst / self.name).read_bytes(), self.photo)
        restore_zip(self.dst, recovery)
        self.assertEqual(self.title(), "destination")

    def test_malformed(self):
        media = "data/" + self.name
        for i, entries in enumerate(({}, {media: b"bad"}, {media: self.photo, "../escape": b"x"},
                                     {media: self.photo, "data/imports/file": b"x"})):
            with self.subTest(case=i):
                with zipfile.ZipFile(self.archive, "w") as z:
                    z.write(self.src / DB, MEMBER)
                    for key, value in entries.items():
                        z.writestr(key, value)
                with self.assertRaises(ValueError):
                    restore_zip(self.dst, self.archive)
                self.assertEqual(self.title(), "destination")
                self.assertFalse((self.dst / self.name).exists())

    def test_media_conflict(self):
        path = self.dst / self.name
        path.parent.mkdir(parents=True)
        path.write_bytes(b"conflict")
        with self.assertRaises(ValueError):
            restore_zip(self.dst, self.archive)
        self.assertEqual(self.title(), "destination")
        self.assertEqual(path.read_bytes(), b"conflict")

    def test_reject_future_schema(self):
        with closing(sqlite3.connect(self.src / DB)) as db:
            db.execute("PRAGMA user_version=3")
        with self.assertRaises(ValueError):
            export_zip(self.src, self.root / "future.zip")

    def test_android_contacts_are_optional(self):
        with closing(sqlite3.connect(self.src / DB)) as db, db:
            db.execute("INSERT INTO people VALUES(1,'Synthetic','','')")
            db.execute("""CREATE TABLE phone_contact_matches(
                     contact_key TEXT PRIMARY KEY,person_id INTEGER NOT NULL
                     REFERENCES people(id) ON DELETE CASCADE)""")
            db.execute("INSERT INTO phone_contact_matches VALUES (?,1)", ("a" * 64,))
        android = export_zip(self.src, self.root / "android.zip")
        recovery = restore_zip(self.dst, android)
        with closing(sqlite3.connect(self.dst / DB)) as db:
            self.assertEqual(db.execute("SELECT * FROM phone_contact_matches").fetchall(), [("a" * 64, 1)])
        restore_zip(self.dst, recovery)
        with closing(sqlite3.connect(self.dst / DB)) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_schema WHERE name='phone_contact_matches'").fetchone())
        with closing(sqlite3.connect(self.src / DB)) as db, db:
            db.execute("UPDATE phone_contact_matches SET contact_key='not-a-hash'")
        with self.assertRaises(ValueError):
            export_zip(self.src, self.root / "bad.zip")
