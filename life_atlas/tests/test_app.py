import base64
import importlib.util
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from contextlib import closing
from pathlib import Path

from PIL import Image
from connectors import SearchPage, SourceIdentity, SourceItem


class LifeAtlasTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        os.environ["LIFE_ATLAS_DATA_DIR"] = self.temp.name
        os.environ.pop("LIFE_ATLAS_SEED_SAMPLE", None)
        spec = importlib.util.spec_from_file_location("life_atlas_app", Path(__file__).parents[1] / "app.py")
        self.app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.app)
        self.app.initialise()

    def tearDown(self):
        self.temp.cleanup()

    def test_fresh_install_is_empty(self):
        snapshot = self.app.snapshot()
        self.assertEqual(snapshot["events"], [])
        self.assertEqual(snapshot["people"], [])
        self.assertEqual(snapshot["chapters"], [])

    def test_browser_can_create_unlinked_records_and_event_metadata(self):
        server = self.app.ThreadingHTTPServer(("127.0.0.1", 0), self.app.Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"

        def post(path, payload):
            request = urllib.request.Request(base + path, json.dumps(payload).encode(),
                                             headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=4) as response:
                self.assertEqual(response.status, 201)
                return json.load(response)["id"]

        kinds = {
            "person": {"name": "Test person"},
            "place": {"name": "Test place"},
            "trip": {"title": "Test trip", "status": "planned"},
            "chapter": {"title": "Test chapter", "start_date": "2026-01-01"},
        }
        for kind, values in kinds.items():
            ident = post("/api/records", {"kind": kind, **values})
            self.assertEqual(self.app.entity_detail(kind, ident)["events"], [])
        event = post("/api/events", {"title": "Test event", "start_date": "2026-02-01", "tags": "test",
                                    "evidence_excerpt": "Fictional evidence", "evidence_source": "Test source"})
        detail = self.app.entity_detail("event", event)
        self.assertEqual(detail["tags"][0]["name"], "test")
        self.assertEqual(detail["evidence"][0]["source_name"], "Test source")

    def test_sample_seed_populates_a_fresh_database(self):
        os.environ["LIFE_ATLAS_SEED_SAMPLE"] = "true"
        self.app.initialise()
        snapshot = self.app.snapshot()
        self.assertEqual(len(snapshot["events"]), 6)
        self.assertEqual(len(snapshot["chapters"]), 1)

    def test_sample_chapter_is_not_added_to_an_existing_timeline(self):
        self.app.save_event({"title": "Real event", "start_date": "2026-09-12"})
        os.environ["LIFE_ATLAS_SEED_SAMPLE"] = "true"
        self.app.initialise()
        snapshot = self.app.snapshot()
        self.assertEqual([event["title"] for event in snapshot["events"]], ["Real event"])
        self.assertEqual(snapshot["chapters"], [])

    def test_event_round_trip(self):
        event_id = self.app.save_event({
            "title": "A remembered day",
            "start_date": "2026-08-21",
            "category": "Life",
            "status": "confirmed",
            "confidence": "0.9",
            "description": "Created by the API-compatible backend",
        })
        detail = self.app.entity_detail("event", event_id)
        self.assertEqual(detail["item"]["title"], "A remembered day")
        self.assertEqual(detail["item"]["end_date"], "2026-08-21")

    def test_whatsapp_search_and_reviewed_promotion_create_durable_evidence(self):
        item = SourceItem(
            source_id="wa-message-1", native_id="native-1", item_type="message",
            timestamp="2026-09-13T09:15:00Z", text="The table is booked for Friday",
            content_hash="a" * 64,
            participants=(SourceIdentity(source_id="contact-1", kind="contact", label="Alex"),),
            metadata={"conversation_id": "chat-1", "conversation_name": "Alex"},
        )

        class Client:
            def search(self, query, *, cursor=None, limit=50):
                return SearchPage(items=(item,), next_cursor=None)

            def item(self, source_id):
                return item

            def context(self, source_id, *, before=5, after=5):
                from connectors import ConversationContext
                return ConversationContext(source_id, "chat-1", "Alex", (item,))

        self.app.make_whatsapp_client = lambda: Client()
        result = self.app.whatsapp_search("booked")
        self.assertEqual(result["items"][0]["source_id"], "wa-message-1")
        context = self.app.whatsapp_context("wa-message-1")
        self.assertEqual(context["conversation_name"], "Alex")
        self.assertEqual(context["items"][0]["source_id"], "wa-message-1")
        with closing(self.app.connect()) as connection, connection:
            person_id = connection.execute("INSERT INTO people(name) VALUES('Alex')").lastrowid
        link = self.app.save_whatsapp_conversation_link({
            "conversation_id": "chat-1", "conversation_name": "Alex", "person_id": person_id,
        })
        self.assertEqual(link["person_name"], "Alex")
        self.assertEqual(self.app.whatsapp_conversation_link("chat-1")["link"]["entity_id"], person_id)
        self.assertEqual(self.app.whatsapp_conversation_link("another-chat"), {"link": None})
        event_id, replayed = self.app.promote_whatsapp_event({
            "source_ids": ["wa-message-1"], "title": "Dinner with Alex",
            "start_date": "2026-09-18", "status": "uncertain", "confidence": 0.6,
        })
        self.assertFalse(replayed)
        detail = self.app.entity_detail("event", event_id)
        self.assertEqual(detail["evidence"][0]["excerpt"], "The table is booked for Friday")
        self.assertEqual(detail["evidence"][0]["source_name"], "WhatsApp")
        self.assertEqual(detail["item"]["review_state"], "needs_review")
        with closing(self.app.connect()) as connection:
            record = connection.execute("SELECT * FROM source_records WHERE external_id='wa-message-1'").fetchone()
            self.assertEqual(record["content_sha256"], "a" * 64)
            self.assertEqual(record["observed_date"], "2026-09-13")
        with self.assertRaisesRegex(ValueError, "already evidence"):
            self.app.promote_whatsapp_event({
                "source_ids": ["wa-message-1"], "title": "Duplicate",
                "start_date": "2026-09-18", "status": "uncertain",
            })

        second_item = SourceItem(
            source_id="wa-message-2", native_id="native-2", item_type="message",
            timestamp="2026-09-13T10:15:00Z", text="Maybe we should go on Friday",
            content_hash="b" * 64,
        )
        Client.item = lambda self, source_id: second_item
        event_id, _ = self.app.promote_whatsapp_event({
            "source_ids": ["wa-message-2"], "title": "Possible Friday plan",
            "start_date": "2026-09-18",
        })
        detail = self.app.entity_detail("event", event_id)
        self.assertEqual(detail["item"]["status"], "uncertain")
        self.assertEqual(detail["item"]["confidence"], 0.6)
        self.assertEqual(detail["item"]["review_state"], "needs_review")

    def test_seeded_timeline_has_valid_date_ranges(self):
        connection = self.app.connect()
        try:
            with connection:
                self.app.seed(connection)
        finally:
            connection.close()
        snapshot = self.app.snapshot()
        self.assertEqual(len(snapshot["events"]), 6)
        self.assertTrue(all(event["start_date"] and event["end_date"] for event in snapshot["events"]))
        self.assertTrue(all(event["end_date"] >= event["start_date"] for event in snapshot["events"]))

    def test_event_edit_updates_core_fields(self):
        event_id = self.app.save_event({
            "title": "Original",
            "start_date": "2026-08-21",
            "category": "Life",
            "status": "confirmed",
            "confidence": "0.8",
        })
        self.app.update_event(event_id, {
            "title": "Updated",
            "start_date": "2026-08-22",
            "end_date": "2026-08-24",
            "category": "Projects",
            "status": "planned",
            "confidence": "0.7",
            "importance": "major",
            "person_ids": [],
        })
        event = self.app.entity_detail("event", event_id)["item"]
        self.assertEqual((event["title"], event["start_date"], event["end_date"]),
                         ("Updated", "2026-08-22", "2026-08-24"))
        self.assertEqual(event["importance"], "major")

    def test_event_validation_rejects_invalid_values(self):
        invalid = {
            "title": "Invalid",
            "start_date": "2026-08-22",
            "end_date": "2026-08-21",
            "confidence": "1.2",
        }
        with self.assertRaisesRegex(ValueError, "End date"):
            self.app.save_event(invalid)

    def test_uncertain_review_can_remain_open_then_resolve(self):
        event_id = self.app.save_event({
            "title": "Uncertain memory",
            "start_date": "2026-08-21",
            "status": "uncertain",
            "confidence": "0.4",
        })
        connection = self.app.connect()
        try:
            review_id = connection.execute(
                "SELECT id FROM review_items WHERE event_id=?", (event_id,)
            ).fetchone()["id"]
        finally:
            connection.close()
        self.app.resolve_review(review_id, "still_uncertain")
        self.assertEqual(self.app.entity_detail("event", event_id)["item"]["review_state"], "needs_review")
        self.app.resolve_review(review_id, "attended")
        event = self.app.entity_detail("event", event_id)["item"]
        self.assertEqual((event["status"], event["review_state"]), ("confirmed", "resolved"))

    def test_backup_is_portable_from_external_data_directory(self):
        backup = self.app.backup()
        with zipfile.ZipFile(backup) as archive:
            self.assertIn("data/life_atlas.sqlite3", archive.namelist())

    def test_photo_upload_person_day_and_backup(self):
        event_id = self.app.save_event({"title": "Photo day", "start_date": "2026-08-21"})
        connection = self.app.connect()
        try:
            with connection:
                connection.execute("INSERT INTO people(name) VALUES('Test person')")
                person_id = connection.execute("SELECT id FROM people WHERE name='Test person'").fetchone()[0]
        finally:
            connection.close()
        output = io.BytesIO(); Image.new("RGB", (32, 24), "blue").save(output, "PNG")
        data_url = "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()
        event_photo = self.app.add_media({"event_id": event_id, "data_url": data_url})
        self.app.add_media({"person_id": person_id, "data_url": data_url})
        self.app.add_media({"captured_date": "2026-08-21", "data_url": data_url})
        self.assertEqual(len(self.app.entity_detail("event", event_id)["media"]), 1)
        self.assertEqual(len(self.app.entity_detail("person", person_id)["media"]), 1)
        self.assertEqual(self.app.snapshot()["daily_media"][0]["captured_date"], "2026-08-21")
        path, mime = self.app.media_file(self.app.connect, self.app.DATA, event_photo["id"])
        self.assertTrue(path.is_file()); self.assertEqual(mime, "image/webp")
        with zipfile.ZipFile(self.app.backup()) as archive:
            self.assertTrue(any(name.startswith("data/media/") for name in archive.namelist()))

    def test_photo_deletion_keeps_shared_file_until_last_reference(self):
        event_id = self.app.save_event({"title": "Shared photo", "start_date": "2026-08-21"})
        output = io.BytesIO(); Image.new("RGB", (32, 24), "green").save(output, "PNG")
        data_url = "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()
        first = self.app.add_media({"event_id": event_id, "data_url": data_url})
        second = self.app.add_media({"captured_date": "2026-08-21", "data_url": data_url})
        path, _ = self.app.media_file(self.app.connect, self.app.DATA, first["id"])
        self.assertFalse(self.app.delete_media(self.app.connect, self.app.DATA, first["id"])["removed_file"])
        self.assertTrue(path.exists())
        self.assertTrue(self.app.delete_media(self.app.connect, self.app.DATA, second["id"])["removed_file"])
        self.assertFalse(path.exists())

    def test_edit_person_manages_canonical_name_and_aliases(self):
        with closing(self.app.connect()) as connection, connection:
            person_id = connection.execute("INSERT INTO people(name) VALUES('Catherine')").lastrowid
        self.app.update_person(person_id, {"name": "Catherine Skews", "aliases": ["Cat", " Cat Skews ", "cat"]})
        detail = self.app.entity_detail("person", person_id)
        self.assertEqual(detail["item"]["name"], "Catherine Skews")
        self.assertEqual([item["alias"] for item in detail["aliases"]], ["Cat", "Cat Skews"])
        with closing(self.app.connect()) as connection, connection:
            self.assertEqual(self.app.resolve_person(connection, "  CAT  ", create=False), person_id)

    def test_person_edit_rejects_name_or_alias_owned_by_another_person(self):
        with closing(self.app.connect()) as connection, connection:
            first = connection.execute("INSERT INTO people(name) VALUES('First')").lastrowid
            second = connection.execute("INSERT INTO people(name) VALUES('Second')").lastrowid
        self.app.update_person(first, {"name": "First", "aliases": ["Shared"]})
        with self.assertRaisesRegex(ValueError, "alias already belongs"):
            self.app.update_person(second, {"name": "Second", "aliases": ["shared"]})

    def test_merge_keeps_android_contact_matches(self):
        with closing(self.app.connect()) as con, con:
            con.execute("""CREATE TABLE phone_contact_matches (
                contact_key TEXT PRIMARY KEY,
                person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE
            )""")
            source = con.execute("INSERT INTO people(name) VALUES('Duplicate')").lastrowid
            target = con.execute("INSERT INTO people(name) VALUES('Survivor')").lastrowid
            con.executemany("INSERT INTO phone_contact_matches VALUES(?,?)",
                            [('a' * 64, source), ('b' * 64, target)])
        self.app.merge_people(source, target)
        with closing(self.app.connect()) as con, con:
            matches = con.execute("SELECT contact_key, person_id FROM phone_contact_matches ORDER BY contact_key")
            self.assertEqual([tuple(row) for row in matches], [('a' * 64, target), ('b' * 64, target)])
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_merge_people_moves_all_relationships_deduplicates_and_audits(self):
        event_one = self.app.save_event({"title": "One", "start_date": "2026-01-01"})
        event_two = self.app.save_event({"title": "Two", "start_date": "2026-01-02"})
        with closing(self.app.connect()) as connection, connection:
            target = connection.execute("INSERT INTO people(name,relationship,notes) VALUES('Catherine Skews','Friend','Target notes')").lastrowid
            source = connection.execute("INSERT INTO people(name,relationship,notes) VALUES('Cat','Friend','Source notes')").lastrowid
            connection.execute("INSERT INTO person_aliases(person_id,alias,normalized_alias,source) VALUES(?,?,?,'manual')", (source, "Kitty", "kitty"))
            connection.execute("INSERT INTO event_people(event_id,person_id,role) VALUES(?,?,'with')", (event_one, target))
            connection.execute("INSERT INTO event_people(event_id,person_id,role) VALUES(?,?,'with')", (event_one, source))
            connection.execute("INSERT INTO event_people(event_id,person_id,role) VALUES(?,?,'with')", (event_two, source))
            connection.execute("INSERT INTO media(person_id,caption) VALUES(?,?)", (source, "Portrait"))
            connection.execute("INSERT INTO entity_links(entity_type,entity_id,label,url) VALUES('person',?,'Profile','https://example.test/cat')", (source,))
        preview = self.app.merge_preview(source, target)
        self.assertEqual(preview["impact"]["events"], 2)
        self.assertEqual(preview["impact"]["overlapping_event_relationships"], 1)
        result = self.app.merge_people(source, target)
        self.assertEqual(result["target_person_id"], target)
        detail = self.app.entity_detail("person", target)
        self.assertEqual(detail["item"]["notes"], "Target notes")
        self.assertEqual(len(detail["events"]), 2)
        self.assertEqual({item["alias"] for item in detail["aliases"]}, {"Cat", "Kitty"})
        self.assertEqual(len(detail["media"]), 1)
        self.assertEqual(len(detail["links"]), 1)
        self.assertEqual(len(detail["merge_history"]), 1)
        with closing(self.app.connect()) as connection, connection:
            self.assertIsNone(connection.execute("SELECT 1 FROM people WHERE id=?", (source,)).fetchone())
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_merge_rejects_self_and_repeated_merge(self):
        with closing(self.app.connect()) as connection, connection:
            target = connection.execute("INSERT INTO people(name) VALUES('Catherine Skews')").lastrowid
            source = connection.execute("INSERT INTO people(name) VALUES('Cat')").lastrowid
        with self.assertRaisesRegex(ValueError, "themselves"):
            self.app.merge_people(source, source)
        self.app.merge_people(source, target)
        with self.assertRaisesRegex(ValueError, "already merged"):
            self.app.merge_people(source, target)

    def test_http_health_and_ingress_safe_relative_assets(self):
        server = self.app.ThreadingHTTPServer(("127.0.0.1", 0), self.app.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            with urllib.request.urlopen(base + "/api/health") as response:
                self.assertEqual(json.load(response), {"status": "ok"})
            with urllib.request.urlopen(base + "/") as response:
                html = response.read().decode()
                self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertIn('src="app.js?', html)
            self.assertNotIn('src="/app.js"', html)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
