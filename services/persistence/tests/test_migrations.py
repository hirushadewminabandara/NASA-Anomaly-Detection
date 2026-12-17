"""R1: migrations apply, are idempotent, and create the 9 section 4.7 tables
+ the append-only triggers - and NOT detection_analytics (D9)."""

from __future__ import annotations

from persistence import migrations
from persistence.db import connect
from conftest import MIGRATIONS_DIR

EXPECTED_TABLES = {
    "candidates", "candidate_assertions", "catalog_matches", "triage_state",
    "review_actions", "reports", "report_signoffs", "audit_log", "outbox",
}
EXPECTED_TRIGGERS = {
    "audit_log_immutable_update", "audit_log_immutable_delete",
    "review_actions_immutable_update", "review_actions_immutable_delete",
}


def _tables(conn):
    return {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_migrated_fixture_is_schema_v1(sqlite_conn):
    assert migrations.schema_version(sqlite_conn) == 1


def test_second_apply_is_a_noop(sqlite_conn):
    assert migrations.apply_migrations(sqlite_conn, MIGRATIONS_DIR) == 0
    assert migrations.schema_version(sqlite_conn) == 1


def test_nine_tables_created(sqlite_conn):
    assert EXPECTED_TABLES <= _tables(sqlite_conn)


def test_detection_analytics_not_created(sqlite_conn):
    # D9: ClickHouse analytics store is a separate concern, not here.
    assert "detection_analytics" not in _tables(sqlite_conn)


def test_four_append_only_triggers_created(sqlite_conn):
    triggers = {r["name"] for r in sqlite_conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
    assert EXPECTED_TRIGGERS <= triggers


def test_migration_idempotent_from_empty(tmp_path):
    conn = connect(tmp_path / "fresh.sqlite3", pragmas={"foreign_keys": True})
    assert migrations.apply_migrations(conn, MIGRATIONS_DIR) == 1
    assert migrations.apply_migrations(conn, MIGRATIONS_DIR) == 0  # idempotent
    assert EXPECTED_TABLES <= _tables(conn)
    conn.close()