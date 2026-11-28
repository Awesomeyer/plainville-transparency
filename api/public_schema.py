"""Read-only public schema compatibility derived from packaged SQL; no migration execution."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations" / "public"
_MIGRATION_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.up\.sql$")


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    up_path: Path
    down_path: Path
    checksum: str


class SchemaCompatibilityError(RuntimeError):
    """Public storage exists but is incompatible with the packaged schema."""


def load_migrations(directory: Path = MIGRATIONS_DIR) -> tuple[Migration, ...]:
    migrations: list[Migration] = []
    for up_path in sorted(directory.glob("*.up.sql")):
        match = _MIGRATION_RE.fullmatch(up_path.name)
        if not match:
            raise SchemaCompatibilityError(f"invalid migration filename: {up_path.name}")
        version = int(match.group(1))
        name = match.group(2)
        down_path = up_path.with_name(up_path.name.replace(".up.sql", ".down.sql"))
        if not down_path.is_file():
            raise SchemaCompatibilityError(f"missing rollback migration: {down_path.name}")
        checksum_payload = up_path.read_bytes() + b"\0-- DOWN --\0" + down_path.read_bytes()
        migrations.append(
            Migration(
                version=version,
                name=name,
                up_path=up_path,
                down_path=down_path,
                checksum=hashlib.sha256(checksum_payload).hexdigest(),
            )
        )
    versions = [migration.version for migration in migrations]
    if versions != sorted(set(versions)) or not versions:
        raise SchemaCompatibilityError("migration versions must be non-empty and unique")
    return tuple(migrations)


def _definition(sql: str) -> str:
    # Exact packaged DDL policy, ignoring whitespace outside SQL string literals only.
    tokens = re.findall(r"'(?:''|[^'])*'|[^'\s]+", sql.strip().rstrip(";"))
    return " ".join(tokens)


def _objects(migrations: tuple[Migration, ...]) -> dict[str, tuple[str, str]]:
    objects = {}
    for migration in migrations:
        statement = ""
        for line in migration.up_path.read_text(encoding="utf-8").splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                match = re.match(r"\s*CREATE (TABLE|INDEX|TRIGGER) ([a-z0-9_]+)\b", statement)
                if match:
                    objects[match[2]] = (match[1].lower(), _definition(statement))
                statement = ""
    return objects


def validate_public_schema(
    db, *, migrations: tuple[Migration, ...] | None = None, allow_prefix: bool = False
) -> str:
    """Require full schema for readers/writers; allow intact prefixes only for migration tools.

    Return absent only if no known or public-namespaced objects remain. Validate metadata
    as rows (never a lossy set/dict), then compare required DDL including columns, keys,
    constraints, indexes and trigger bodies. SQL is read and inspected, never executed.
    """
    migrations = migrations if migrations is not None else load_migrations()
    expected = _objects(migrations)
    rows = db.execute("SELECT type, name, sql FROM sqlite_master").fetchall()
    actual = {}
    for row in rows:
        name = row["name"].lower()
        if name in actual and (name in expected or name.startswith(("public_", "idx_public_"))):
            raise SchemaCompatibilityError("duplicate public schema object name")
        actual[name] = (row["type"], _definition(row["sql"] or ""))
    present = {
        name for name in actual if name in expected or name.startswith(("public_", "idx_public_"))
    }
    if not present:
        return "absent"
    if actual.get("schema_migrations") != expected.get("schema_migrations"):
        raise SchemaCompatibilityError("missing or incompatible migration table")
    applied = db.execute(
        "SELECT version, name, checksum FROM schema_migrations ORDER BY version"
    ).fetchall()
    wanted = [(m.version, m.name, m.checksum) for m in migrations]
    observed = [(row["version"], row["name"], row["checksum"]) for row in applied]
    if (
        not observed
        or observed != wanted[: len(observed)]
        or (not allow_prefix and observed != wanted)
    ):
        raise SchemaCompatibilityError("public migration versions, checksum or name mismatch")
    required = _objects(migrations[: len(observed)])
    if present != set(required) or any(
        actual.get(name) != definition for name, definition in required.items()
    ):
        raise SchemaCompatibilityError("missing or incompatible public schema objects")
    return "compatible"
