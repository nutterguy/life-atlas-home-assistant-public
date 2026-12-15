"""Read-only timeline API. Dates are inclusive and pages are newest first."""

from datetime import date
from urllib.parse import parse_qs

# Restrict the event IDs before enriching the page with relationships.
SELECT = """
 SELECT e.*, p.name place_name, p.city, p.country, p.latitude, p.longitude,
 t.title trip_title,
 (SELECT GROUP_CONCAT(DISTINCT pe.name) FROM event_people ep
    JOIN people pe ON pe.id=ep.person_id WHERE ep.event_id=e.id) people,
 (SELECT GROUP_CONCAT(pa.alias) FROM event_people ep
    JOIN person_aliases pa ON pa.person_id=ep.person_id WHERE ep.event_id=e.id) people_aliases,
 (SELECT COUNT(*) FROM evidence ev WHERE ev.event_id=e.id) evidence_count
 FROM events e LEFT JOIN places p ON p.id=e.place_id LEFT JOIN trips t ON t.id=e.trip_id
"""
ORDER = " ORDER BY e.start_date DESC, e.id DESC"


def summary(con):
    counts = [list(row) for row in con.execute(
        "SELECT category, count(*) FROM events GROUP BY category ORDER BY count(*) DESC, category")]
    major = "SELECT id FROM events e WHERE importance='major'" + ORDER + " LIMIT 6"
    latest = "SELECT id FROM events e" + ORDER + " LIMIT 1"
    recent = "SELECT id FROM events e WHERE start_date<=date('now')" + ORDER + " LIMIT 1"
    upcoming = "SELECT id FROM events e WHERE start_date>date('now') ORDER BY start_date,id LIMIT 1"
    highlights = major.replace("importance='major'", "importance='major' AND start_date<=date('now')")
    keys = (major, latest, recent, upcoming, highlights)
    sql = SELECT + " WHERE e.id IN (" + " UNION ".join(f"SELECT * FROM ({q})" for q in keys) + ")" + ORDER
    return {"event_count": sum(count for _, count in counts), "category_counts": counts,
            "events": [dict(row) for row in con.execute(sql)]}


def iso(value):
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("Expected YYYY-MM-DD")
    return value


def page(con, query):
    args = parse_qs(query, keep_blank_values=True, max_num_fields=8)
    if args.keys() - {"start", "end", "cursor", "limit", "category", "status", "importance"} or any(
            len(values) != 1 for values in args.values()):
        raise ValueError("Invalid timeline parameters")
    params = {name: values[0] for name, values in args.items()}
    limit = int(params.pop("limit", "100"))
    if not 1 <= limit <= 200:
        raise ValueError("Invalid page size")
    clauses = ["1"]
    if "start" in params:
        iso(params["start"])
        clauses.append("coalesce(nullif(e.end_date,''),e.start_date) >= :start")
    if "end" in params:
        iso(params["end"])
        clauses.append("e.start_date <= :end")
    if params.get("start", "") > params.get("end", "9999-12-31"):
        raise ValueError("Invalid interval")
    for key in ("category", "status", "importance"):
        if key in params:
            clauses.append(f"e.{key} = :{key}")
    if "cursor" in params:
        day, key = params.pop("cursor").split(":")
        if not 0 < int(key) < 2**63:
            raise ValueError("Invalid ID")
        params.update(day=iso(day), key=int(key))
        clauses.append("(e.start_date,e.id) < (:day,:key)")
    sql = SELECT + " WHERE " + " AND ".join(clauses) + ORDER + " LIMIT :size"
    rows = [dict(row) for row in con.execute(sql, dict(params, size=limit+1))]
    cursor = None
    if len(rows) > limit:
        rows.pop()
        cursor = f"{rows[-1]['start_date']}:{rows[-1]['id']}"
    return {"events": rows, "next_cursor": cursor}
