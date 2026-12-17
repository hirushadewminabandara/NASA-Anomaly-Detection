"""Persistence CLI (R9).

    python -m persistence migrate --config config.example.yaml
    python -m persistence verify-chain --config config.example.yaml
    python -m persistence --help

``migrate`` applies pending SQL migrations (idempotent) and prints the applied
count + resulting schema_version. ``verify-chain`` recomputes the audit_log
hash chain and exits 0 when valid / 1 when tampered.
"""

from __future__ import annotations

import argparse
import sys

from persistence.config import PersistenceConfig
from persistence.db import connect_config
from persistence.migrations import apply_migrations, schema_version
from persistence.repositories.audit_repo import SqliteAuditRepository


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="persistence",
        description="ASTRA persistence scaffold CLI (parent section 4.7 transactional store)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_migrate = sub.add_parser("migrate", help="apply pending SQL migrations (idempotent)")
    p_migrate.add_argument("--config", required=True, help="path to the config YAML")

    p_verify = sub.add_parser(
        "verify-chain", help="recompute the audit_log hash chain (exit 0 valid / 1 tampered)"
    )
    p_verify.add_argument("--config", required=True, help="path to the config YAML")

    args = parser.parse_args(argv)
    config = PersistenceConfig.load(args.config)
    conn = connect_config(config)

    if args.command == "migrate":
        applied = apply_migrations(conn, config.migrations_dir)
        print(f"applied {applied} migration(s); schema_version={schema_version(conn)}")
        return 0

    if args.command == "verify-chain":
        ok = SqliteAuditRepository(conn).verify_chain()
        print("audit hash chain: VALID" if ok else "audit hash chain: TAMPERED")
        return 0 if ok else 1

    return 2


if __name__ == "__main__":
    sys.exit(main())