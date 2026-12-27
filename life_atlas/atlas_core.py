"""Life Atlas portable core. Keep identical across Windows, Android and Home Assistant."""
import math
from datetime import date

CORE_VERSION = "1.0.1"
APPLICATION_ID = 0x4C41544C
SCHEMA_VERSION = 2
STATES = ("confirmed", "booked", "planned", "cancelled", "resold", "uncertain")
IMPORTANCE = ("major", "medium", "minor")


def migrate(con, *, schema_sql=None):
    current_version = int(con.execute("PRAGMA user_version").fetchone()[0])
    if current_version > SCHEMA_VERSION:
        raise ValueError(f"Database schema version {current_version} is newer than this Life Atlas build")
    if schema_sql is not None:
        # Legacy media predates the index on its digest.
        media = {row[1] for row in con.execute("PRAGMA table_info(media)")}
        if media and "sha256" not in media:
            con.execute("ALTER TABLE media ADD COLUMN sha256 TEXT DEFAULT ''")
        con.executescript(schema_sql)
    columns = {r[1] for r in con.execute("PRAGMA table_info(events)")}
    additions = {
        "notable_score": "REAL NOT NULL DEFAULT 0.5",
        "date_precision": "TEXT NOT NULL DEFAULT 'day'",
        "memory": "TEXT NOT NULL DEFAULT ''",
    }
    for name, definition in additions.items():
        if name not in columns:
            con.execute(f"ALTER TABLE events ADD COLUMN {name} {definition}")
    con.execute("UPDATE events SET end_date=start_date WHERE end_date IS NULL OR end_date=''")
    media_columns = {r[1] for r in con.execute("PRAGMA table_info(media)")}
    media_additions = {
        "person_id": "INTEGER REFERENCES people(id) ON DELETE CASCADE",
        "source_ref": "TEXT DEFAULT ''",
        "mime_type": "TEXT NOT NULL DEFAULT 'image/webp'",
        "sha256": "TEXT DEFAULT ''",
        "width": "INTEGER",
        "height": "INTEGER",
        "created_at": "TEXT NOT NULL DEFAULT ''",
    }
    for name, definition in media_additions.items():
        if name not in media_columns:
            con.execute(f"ALTER TABLE media ADD COLUMN {name} {definition}")
    con.execute("CREATE INDEX IF NOT EXISTS idx_media_person ON media(person_id,is_featured)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_media_date ON media(captured_date,is_featured)")
    con.execute(f"PRAGMA application_id={APPLICATION_ID}")
    con.execute(f"PRAGMA user_version={SCHEMA_VERSION}")


def normalize_person_name(value):
    return " ".join(str(value or "").strip().split()).casefold()


def _person_name_owner(con, normalized_name, exclude_person_id=None):
    for person in con.execute("SELECT id,name FROM people"):
        if person["id"] != exclude_person_id and normalize_person_name(person["name"]) == normalized_name:
            return person["id"]
    alias = con.execute("SELECT person_id FROM person_aliases WHERE normalized_alias=?", (normalized_name,)).fetchone()
    if alias and alias["person_id"] != exclude_person_id:
        return alias["person_id"]
    return None


def resolve_person(con, name, create=True):
    display_name = " ".join(str(name or "").strip().split())
    normalized = normalize_person_name(display_name)
    if not normalized:
        raise ValueError("Person name is required")
    for person in con.execute("SELECT id,name FROM people"):
        if normalize_person_name(person["name"]) == normalized:
            return person["id"]
    alias = con.execute("SELECT person_id FROM person_aliases WHERE normalized_alias=?", (normalized,)).fetchone()
    if alias:
        return alias["person_id"]
    if not create:
        return None
    return con.execute("INSERT INTO people(name) VALUES(?)", (display_name,)).lastrowid


def parse_iso_date(value, label="Date"):
    value = str(value or "").strip()
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{label} must use YYYY-MM-DD") from None
    if parsed.isoformat() != value:
        raise ValueError(f"{label} must use YYYY-MM-DD")
    return parsed


def validate_event_values(payload):
    title = payload.get("title", "").strip()
    start_date = payload.get("start_date", "").strip()
    end_date = (payload.get("end_date") or "").strip() or start_date
    if not title:
        raise ValueError("Title is required")
    start = parse_iso_date(start_date, "Start date")
    end = parse_iso_date(end_date, "End date")
    if end < start:
        raise ValueError("End date cannot be before start date")
    status = payload.get("status", "confirmed")
    importance = payload.get("importance", "medium")
    if status not in STATES or importance not in IMPORTANCE:
        raise ValueError("Invalid status or importance")
    confidence = float(payload.get("confidence", 1))
    if not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ValueError("Confidence must be between 0 and 1")
    return title, start_date, end_date, status, importance, confidence
