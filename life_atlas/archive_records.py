"""Validated creation and editing of portable archive records."""

import math


CHOICES = {
    "person": ("people", "name"),
    "place": ("places", "name"),
    "trip": ("trips", "title"),
    "event": ("events", "title"),
}


def text(value, limit, label, *, required=False):
    value = str(value or "").strip()
    if len(value) > limit or required and not value:
        raise ValueError(f"Enter {label} of up to {limit} characters.")
    return value


def number(value, lower, upper, label):
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"Enter {label} between {lower} and {upper}.") from None
    if not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError(f"Enter {label} between {lower} and {upper}.")
    return value


def ref(con, kind, value):
    if value in (None, ""):
        return None
    table, _ = CHOICES[kind]
    identity = int(value)
    if not con.execute(f"SELECT 1 FROM {table} WHERE id=?", (identity,)).fetchone():
        raise ValueError(f"Choose an existing {kind}.")
    return identity


def normalized(value):
    return " ".join(value.split()).casefold()


def name_owner(con, value, excluding):
    for row in con.execute("SELECT id,name FROM people WHERE id IS NOT ?", (excluding,)):
        if normalized(row["name"]) == value:
            return row["id"]
    owner = con.execute("SELECT person_id FROM person_aliases WHERE normalized_alias=? AND person_id IS NOT ?",
                        (value, excluding)).fetchone()
    return owner[0] if owner else None


def save_entity(con, request, parse_day, states):
    kind, identity = request.get("kind"), request.get("id")
    if kind == "person":
        name = " ".join(text(request.get("name"), 250, "a name", required=True).split())
        existing = ref(con, kind, identity)
        if name_owner(con, normalized(name), existing):
            raise ValueError("That name already belongs to another person or alias.")
        fields = {"name": name, "relationship": text(request.get("relationship"), 100, "a relationship"),
                  "notes": text(request.get("notes"), 16000, "notes")}
    elif kind == "place":
        fields = {key: text(request.get(key), 250, f"a {key}", required=key == "name")
                  for key in ("name", "city", "region", "country")}
        fields["notes"] = text(request.get("notes"), 16000, "notes")
        lat, lon = request.get("latitude"), request.get("longitude")
        if lat not in (None, "") or lon not in (None, ""):
            fields.update(latitude=number(lat, -90, 90, "latitude"), longitude=number(lon, -180, 180, "longitude"))
        else:
            fields.update(latitude=None, longitude=None)
        if con.execute("SELECT 1 FROM places WHERE name=? AND city=? AND country=? AND id IS NOT ?",
                       (fields["name"], fields["city"], fields["country"], identity)).fetchone():
            raise ValueError("A place with this name, city and country already exists.")
    elif kind == "trip":
        start = parse_day(request["start_date"]) if request.get("start_date") else None
        end = parse_day(request["end_date"]) if request.get("end_date") else start
        if end and (not start or end < start):
            raise ValueError("Enter a start date on or before the end date.")
        status = request.get("status")
        if status not in states:
            raise ValueError("Choose a valid attendance state.")
        fields = {"title": text(request.get("title"), 250, "a title", required=True), "start_date": start,
                  "end_date": end, "status": status, "notes": text(request.get("notes"), 16000, "notes")}
    elif kind == "chapter":
        start = parse_day(request.get("start_date"))
        end = parse_day(request["end_date"]) if request.get("end_date") else None
        if end and end < start:
            raise ValueError("Enter a start date on or before the end date.")
        fields = {"title": text(request.get("title"), 250, "a title", required=True), "start_date": start,
                  "end_date": end, "summary": text(request.get("summary"), 16000, "a summary")}
    else:
        raise ValueError("Choose a person, place, trip or chapter.")
    table = "chapters" if kind == "chapter" else CHOICES[kind][0]
    if identity in (None, ""):
        if kind == "person":
            fields["id"] = con.execute("""SELECT 1+MAX(id) FROM (
                SELECT id FROM people UNION ALL SELECT source_person_id FROM person_merge_history UNION ALL SELECT 0
                )""").fetchone()[0]
        placeholders = ",".join("?" for _ in fields)
        identity = con.execute(f"INSERT INTO {table}({','.join(fields)}) VALUES({placeholders})", tuple(fields.values())).lastrowid
    else:
        identity = int(identity)
        if not con.execute(f"SELECT 1 FROM {table} WHERE id=?", (identity,)).fetchone():
            raise ValueError(f"Choose an existing {kind}.")
        columns = ",".join(f"{name}=?" for name in fields)
        con.execute(f"UPDATE {table} SET {columns} WHERE id=?", (*fields.values(), identity))
    if kind == "person" and "aliases" in request:
        active = {}
        names = str(request.get("aliases") or "").splitlines()
        if len(names) > 100:
            raise ValueError("Enter up to 100 aliases.")
        for name in names:
            alias = " ".join(text(name, 250, "an alias").split())
            token = normalized(alias)
            if token and token != normalized(fields["name"]):
                if name_owner(con, token, identity):
                    raise ValueError("An alias already belongs to another person.")
                active[token] = alias
        current = {row["normalized_alias"]: row["alias"] for row in con.execute(
            "SELECT normalized_alias,alias FROM person_aliases WHERE person_id=?", (identity,))}
        con.executemany("DELETE FROM person_aliases WHERE person_id=? AND normalized_alias=?",
                        ((identity, token) for token in current.keys() - active.keys()))
        for token, alias in active.items():
            if current.get(token) != alias:
                con.execute("""INSERT INTO person_aliases(person_id,alias,normalized_alias,source) VALUES(?,?,?,'manual')
                    ON CONFLICT(normalized_alias) DO UPDATE SET alias=excluded.alias""", (identity, alias, token))
    return {"id": identity}


def add_event_metadata(con, event_id, request, parse_day):
    evidence = request.get("evidence")
    if evidence:
        if not isinstance(evidence, dict):
            raise ValueError("Choose valid evidence fields.")
        excerpt = text(evidence.get("excerpt"), 8000, "evidence notes", required=True)
        source = text(evidence.get("source"), 250, "a source name") or "Manual"
        observed_date = parse_day(evidence["date"]) if evidence.get("date") else None
        source_ref = text(evidence.get("reference"), 2048, "a source reference")
        con.execute("INSERT INTO sources(name,source_type) VALUES(?,'manual') ON CONFLICT(name) DO NOTHING", (source,))
        source_id = con.execute("SELECT id FROM sources WHERE name=?", (source,)).fetchone()[0]
        con.execute("""INSERT INTO evidence(event_id,source_id,evidence_type,source_ref,observed_date,excerpt,confidence)
            SELECT ?,?,'manual',?,?,?,1 WHERE NOT EXISTS(SELECT 1 FROM evidence
            WHERE event_id=? AND source_id=? AND evidence_type='manual' AND source_ref=? AND observed_date IS ? AND excerpt=?)""",
                    (event_id, source_id, source_ref, observed_date, excerpt, event_id, source_id, source_ref, observed_date, excerpt))

    if isinstance(request.get("tags"), str):
        names = {text(name, 80, "a tag") for name in request["tags"].split(",")} - {""}
        if len(names) > 25:
            raise ValueError("Enter up to 25 tags at a time.")
        for name in sorted(names):
            con.execute("INSERT INTO tags(name) VALUES(?) ON CONFLICT(name) DO NOTHING", (name,))
            con.execute("""INSERT INTO event_tags(event_id,tag_id)
                SELECT ?,id FROM tags WHERE name=? ON CONFLICT(event_id,tag_id) DO NOTHING""", (event_id, name))
