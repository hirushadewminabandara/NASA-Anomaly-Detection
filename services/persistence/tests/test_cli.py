"""R9: the CLI - ``migrate`` (idempotent) and ``verify-chain`` (exit 0 valid /
1 tampered), plus ``--help``. Driven by calling ``main()`` directly with argv
(no subprocess), against a temp SQLite DB + the real migrations directory."""

from __future__ import annotations

import pytest
from conftest import MIGRATIONS_DIR, make_audit_event
from persistence.__main__ import main
from persistence.db import connect
from persistence.repositories.audit_repo import SqliteAuditRepository


def _write_config(tmp_path, db_path):
    config = tmp_path / "config.yaml"
    db_str = str(db_path).replace("\\", "/")
    mig_str = str(MIGRATIONS_DIR).replace("\\", "/")
    config.write_text(
        "schema_version: astra.persistence.config.v1\n"
        f'database:\n  path: "{db_str}"\n'
        f'migrations:\n  dir: "{mig_str}"\n',
        encoding="utf-8",
    )
    return config


def test_cli_migrate_is_idempotent(tmp_path, capsys):
    config = _write_config(tmp_path, tmp_path / "cli.sqlite3")
    assert main(["migrate", "--config", str(config)]) == 0
    assert "applied 1 migration" in capsys.readouterr().out
    assert main(["migrate", "--config", str(config)]) == 0
    assert "applied 0 migration" in capsys.readouterr().out  # idempotent


def test_cli_verify_chain_valid_then_tampered(tmp_path, capsys):
    db_path = tmp_path / "cli.sqlite3"
    config = _write_config(tmp_path, db_path)
    assert main(["migrate", "--config", str(config)]) == 0
    capsys.readouterr()

    conn = connect(db_path, pragmas={"foreign_keys": True})
    repo = SqliteAuditRepository(conn)
    repo.append_audit(make_audit_event("e1"))
    repo.append_audit(make_audit_event("e2"))
    conn.close()

    assert main(["verify-chain", "--config", str(config)]) == 0
    assert "VALID" in capsys.readouterr().out

    # Tamper out-of-band (drop the trigger, alter a row), then re-verify.
    conn = connect(db_path, pragmas={"foreign_keys": True})
    conn.execute("DROP TRIGGER audit_log_immutable_update")
    conn.execute("UPDATE audit_log SET action='tampered' WHERE event_id='e1'")
    conn.close()

    assert main(["verify-chain", "--config", str(config)]) == 1
    assert "TAMPERED" in capsys.readouterr().out


def test_cli_help_exits_zero():
    with pytest.raises(SystemExit) as ei:
        main(["--help"])
    assert ei.value.code == 0