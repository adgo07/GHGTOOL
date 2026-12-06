"""SQLite migration primitives for the isolated application databases."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from packages.product_version import CORE_VERSION


DatabaseKind = Literal["catalog", "user", "records", "projects"]
DATABASE_KINDS = frozenset({"catalog", "user", "records", "projects"})
_MIGRATION_NAME = re.compile(r"^(?P<version>[0-9]+)_(?P<name>[a-z0-9][a-z0-9_.-]*)\.sql$")
_DETERMINISTIC_TIMESTAMP = "1970-01-01T00:00:00+00:00"


def _statements(sql: str) -> Iterator[str]:
    """Split a migration at SQLite statement boundaries, including triggers."""
    parts = sql.split(";")
    statement = ""
    for part in parts[:-1]:
        statement += part + ";"
        if sqlite3.complete_statement(statement):
            yield statement
            statement = ""
    statement += parts[-1]
    if statement.strip():
        yield statement


class MigrationError(RuntimeError):
    """Raised when a database cannot be migrated safely."""


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    path: Path
    sql: str


class MigrationRunner:
    """Discover and apply ordered SQL migrations for one database kind."""

    def __init__(self, migrations_root: str | Path | None = None) -> None:
        project_root = Path(__file__).resolve().parents[2]
        self.migrations_root = Path(migrations_root or project_root / "migrations")

    def discover(self, kind: DatabaseKind) -> tuple[Migration, ...]:
        self._check_kind(kind)
        directory = self.migrations_root / kind
        if not directory.is_dir():
            raise MigrationError(f"migration directory does not exist: {directory}")
        migrations: list[Migration] = []
        versions: set[int] = set()
        for path in sorted(directory.glob("*.sql")):
            match = _MIGRATION_NAME.fullmatch(path.name)
            if match is None:
                raise MigrationError(f"invalid migration filename: {path.name}")
            version = int(match.group("version"))
            if version in versions:
                raise MigrationError(f"duplicate migration version {version} for {kind}")
            versions.add(version)
            try:
                sql = path.read_text(encoding="utf-8")
            except OSError as exc:
                raise MigrationError(f"cannot read migration {path}: {exc}") from exc
            migrations.append(Migration(version, match.group("name"), path, sql))
        if not migrations:
            raise MigrationError(f"no migrations found for {kind}")
        return tuple(sorted(migrations, key=lambda item: item.version))

    def apply(
        self,
        connection: sqlite3.Connection,
        kind: DatabaseKind,
        *,
        deterministic: bool = True,
        metadata: Mapping[str, str] | None = None,
    ) -> str:
        migrations = self.discover(kind)
        schema_version = f"{migrations[-1].version:03d}"
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            # Obtain the write reservation before reading history. A second
            # process sees the first process's committed schema and metadata.
            connection.execute("BEGIN IMMEDIATE")
            try:
                self._apply_pending(connection, kind, migrations, deterministic)
                if metadata is not None:
                    connection.executemany(
                        "INSERT INTO database_metadata(key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        {**metadata, "schema_version": schema_version}.items(),
                    )
                connection.execute("COMMIT")
            except BaseException:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise
        except sqlite3.Error as exc:
            raise MigrationError(f"failed to migrate {kind}: {exc}") from exc
        return schema_version

    @staticmethod
    def _apply_pending(
        connection: sqlite3.Connection,
        kind: DatabaseKind,
        migrations: tuple[Migration, ...],
        deterministic: bool,
    ) -> None:
        history_exists = connection.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='schema_migrations'"
        ).fetchone()
        applied = (
            dict(connection.execute("SELECT version, name FROM schema_migrations"))
            if history_exists else {}
        )
        known_migrations = {migration.version: migration.name for migration in migrations}
        unknown_versions = sorted(set(applied) - set(known_migrations))
        if unknown_versions:
            raise MigrationError(
                f"database contains unknown migration version(s) for {kind}: "
                f"{unknown_versions}"
            )

        for migration in migrations:
            existing_name = applied.get(migration.version)
            if existing_name is not None:
                if existing_name != migration.name:
                    raise MigrationError(
                        f"migration version {migration.version} name mismatch: "
                        f"{existing_name!r} != {migration.name!r}"
                    )
                continue
            timestamp = _DETERMINISTIC_TIMESTAMP
            if not deterministic:
                timestamp = datetime.now(timezone.utc).isoformat()
            try:
                # executescript() on this connection would commit before running
                # the script, releasing the lock used for the history check.
                for statement in _statements(migration.sql):
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) VALUES (?, ?, ?)",
                    (migration.version, migration.name, timestamp),
                )
            except sqlite3.Error as exc:
                raise MigrationError(f"failed migration {migration.path}: {exc}") from exc

    @staticmethod
    def _check_kind(kind: str) -> None:
        if kind not in DATABASE_KINDS:
            raise MigrationError(f"unknown database kind: {kind!r}")


def initialize_database(
    path: str | Path,
    kind: DatabaseKind,
    *,
    app_version: str = CORE_VERSION,
    data_version: str = "not_applicable",
    deterministic: bool = True,
    runner: MigrationRunner | None = None,
) -> Path:
    """Create or migrate one isolated database and write independent metadata."""

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    migration_runner = runner or MigrationRunner()
    try:
        connection = sqlite3.connect(destination, timeout=30)
    except sqlite3.Error as exc:
        raise MigrationError(f"cannot open database {destination}: {exc}") from exc
    try:
        migration_runner.apply(
            connection, kind, deterministic=deterministic,
            metadata={"app_version": app_version, "data_version": data_version},
        )
    finally:
        connection.close()
    return destination
