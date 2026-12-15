"""Portable ZIP v2. Keep identical in the Windows and Home Assistant apps."""
import hashlib
import os
import re
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from contextlib import closing
from pathlib import Path

from atlas_core import APPLICATION_ID, SCHEMA_VERSION

DB = "life_atlas.sqlite3"
MEMBER = "data/" + DB
MEDIA = re.compile(r"media/([a-f0-9]{2})/([a-f0-9]{64})\.webp")
LIMIT = 512 * 1024**2
ENTRIES = 5000


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _read(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    return closing(db)


def _signature(sql):
    # Preserve literals while allowing spacing and reordered legacy ALTER columns.
    tokens = re.findall(r"'(?:''|[^'])*'|\w+|[^\s]", sql)
    if tokens[:3] not in (["CREATE", "TABLE", "events"], ["CREATE", "TABLE", "media"]):
        return tuple(tokens)
    columns, column, depth = [], [], 0
    for token in tokens[4:-1] + [","]:
        if token == "," and not depth:
            if tokens[2] == "media" and column == ["created_at", "TEXT", "NOT", "NULL", "DEFAULT", "''"]:
                column[-1] = "CURRENT_TIMESTAMP"
            columns.append(tuple(column))
            column = []
        else:
            depth += int(token == "(") - int(token == ")")
            column.append(token)
    return tuple(sorted(columns))


CONTACTS = _signature("""CREATE TABLE phone_contact_matches (
    contact_key TEXT PRIMARY KEY,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE
)""")


def _inspect(path):
    with _read(path) as db:
        _check(db.execute("PRAGMA application_id").fetchone() == (APPLICATION_ID,) and
               db.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,), "Expected Life Atlas schema v2")
        objects = db.execute("SELECT type, name, sql FROM sqlite_schema WHERE sql IS NOT NULL").fetchall()
        _check(all(kind in ("table", "index") and "VIRTUAL TABLE" not in sql.upper()
                   for kind, _, sql in objects), "Unsupported active schema")
        _check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
               and not db.execute("PRAGMA foreign_key_check").fetchone(), "Database integrity check failed")
        references = set()
        for name, digest in db.execute("SELECT local_path,sha256 FROM media WHERE local_path <> ''"):
            match = MEDIA.fullmatch(name)
            _check(match and match[2].startswith(match[1]) and (not digest or match[2] == digest),
                   "Invalid media reference")
            references.add(name)
        schema = set()
        for kind, name, sql in objects:
            if name == "phone_contact_matches":
                _check(kind == "table" and _signature(sql) == CONTACTS, "Invalid Android contact schema")
                for key, in db.execute("SELECT contact_key FROM phone_contact_matches"):
                    _check(isinstance(key, str) and re.fullmatch("[a-f0-9]{64}", key),
                           "Invalid Android contact key")
            else:
                schema.add((kind, name, _signature(sql)))
        return references, schema


def _media(root, name):
    path = root / name
    _check(path.resolve() == root.resolve() / name, "Linked media path")
    return path


def _verify(path):
    with path.open("rb") as stream:
        _check(hashlib.file_digest(stream, "sha256").hexdigest() == path.stem, "Media hash mismatch")


def _copy_database(source, destination):
    # SQLite's backup API commits the replacement atomically, including in WAL mode.
    with _read(source) as src, closing(sqlite3.connect(destination)) as dst:
        dst.execute("PRAGMA foreign_keys=ON")
        src.backup(dst)


def export_zip(data: Path, destination: Path) -> Path:
    """Create a new private, unencrypted archive. Never overwrite an existing file."""
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        snapshot = Path(tmp) / DB
        _copy_database(data / DB, snapshot)
        references, _ = _inspect(snapshot)
        _check(len(references) < ENTRIES, "Too many files for portable transfer")
        size = snapshot.stat().st_size
        _check(size <= LIMIT, "Database exceeds transfer limit")
        fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
        try:
            with os.fdopen(fd, "wb") as stream, zipfile.ZipFile(stream, "w") as archive:
                archive.write(snapshot, MEMBER)
                for name in sorted(references):
                    path = _media(data, name)
                    size += path.stat().st_size
                    _check(size <= LIMIT, "Archive exceeds transfer limit")
                    digest = hashlib.sha256()
                    with path.open("rb") as source, archive.open("data/" + name, "w") as out:
                        while block := source.read(1024**2):
                            digest.update(block)
                            out.write(block)
                    _check(digest.hexdigest() == path.stem, "Media hash mismatch")
            _check(destination.stat().st_size <= LIMIT, "Archive exceeds transfer limit")
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
    return destination


def _stage(archive, stage):
    _check(archive.stat().st_size <= LIMIT, "Archive exceeds transfer limit")
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        names = set(source.namelist())
        _check(MEMBER in names and len(names) == len(entries) <= ENTRIES, "Invalid archive inventory")
        _check(sum(x.file_size for x in entries) <= 2 * LIMIT, "Expanded archive exceeds limit")
        for entry in entries:
            name = entry.filename
            _check(entry.orig_filename == name and (name == MEMBER or
                   name.startswith("data/") and MEDIA.fullmatch(name[5:])), "Invalid archive path")
            _check((entry.external_attr >> 16) & 0o170000 in (0, 0o100000)
                   and not entry.flag_bits & 1 and entry.compress_type in (0, 8)
                   and entry.file_size <= min(LIMIT, 100 * max(1, entry.compress_size)),
                   "Unsupported ZIP entry")
            path = stage / name[5:]
            path.parent.mkdir(parents=True, exist_ok=True)
            with source.open(entry) as src, path.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if name != MEMBER:
                _verify(path)
    refs, schema = _inspect(stage / DB)
    _check(names == {MEMBER} | {"data/" + n for n in refs}, "Archive media differs from database")
    return refs, schema


def restore_zip(data: Path, archive: Path) -> Path:
    """Offline Windows restore into an initialized installation. Return the recovery ZIP."""
    live = data / DB
    _check(live.is_file() and not live.is_symlink(), "Initialize and close Life Atlas first")
    with tempfile.TemporaryDirectory(dir=data) as tmp:
        stage = Path(tmp)
        refs, schema = _stage(archive, stage)
        _check(schema == _inspect(live)[1], "Different schema. Update both editions before restoring.")
        for name in refs:
            target = _media(data, name)
            if target.exists():
                _verify(target)
        backups = data / "backups"
        _check(backups.resolve() == data.resolve() / "backups", "Linked backup directory")
        backups.mkdir(mode=0o700, exist_ok=True)
        recovery = export_zip(data, backups / f"rollback-{uuid.uuid4().hex}.zip")
        # Install immutable blobs first. Preserve existing files for rollback.
        for name in refs:
            target = _media(data, name)
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(stage / name, target)
        _copy_database(stage / DB, live)
        _inspect(live)
        return recovery
