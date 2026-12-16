"""Web zod-schema validation runner (task R2 step 9, R9).

Runs the committed Node/tsx script (``scripts/validate_candidate.mts``)
which imports the REAL ``services/web/bff/src/schemas/candidate.ts``
through tsx - never a copy, never a re-implementation. The script exits
0 (all records valid), 1 (at least one invalid; zod issues printed to
stderr) or 2 (usage/IO error).

Node/tsx availability: the web workspace's ``node_modules`` must exist on
disk (from ``npm install`` in ``services/web``). If it is genuinely
absent, :func:`validate_record` raises :class:`NodeToolchainUnavailable`
- tests skip with a clear reason per task R9 (never silently), and the
CLI reports the npm-install step and exits 1.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from integration.config import IntegrationConfig


class NodeToolchainUnavailable(RuntimeError):
    """node/tsx or the web node_modules is absent (task R9)."""


@dataclass(frozen=True)
class ZodResult:
    """Outcome of one zod validation run."""

    passed: bool
    exit_code: int
    output: str
    command: tuple[str, ...]


def validate_record(
    record_path: str | Path,
    cfg: "IntegrationConfig",
    *,
    timeout_s: int = 180,
) -> ZodResult:
    """Validate a JSON file (bare record, ``{"candidate": ...}`` or
    ``{"candidates": [...]}``) against the real web zod schema. Raises
    :class:`NodeToolchainUnavailable` when the toolchain is absent."""
    record_path = Path(record_path)
    if not record_path.is_file():
        raise FileNotFoundError(f"record to validate not found: {record_path}")
    tsx = Path(cfg.node_tsx)
    script = Path(cfg.validate_script)
    if not tsx.is_file() or not script.is_file():
        raise NodeToolchainUnavailable(
            f"tsx toolchain incomplete (tsx={tsx}, script={script}) - run "
            "`npm install` in services/web first (task R9)"
        )
    cmd = (cfg.node_executable, str(tsx), str(script), str(record_path))
    try:
        proc = subprocess.run(
            list(cmd), capture_output=True, text=True, timeout=timeout_s
        )
    except FileNotFoundError as exc:
        raise NodeToolchainUnavailable(f"node executable not found: {exc}") from exc
    except subprocess.TimeoutExpired:
        raise NodeToolchainUnavailable(
            f"tsx validation timed out after {timeout_s}s"
        ) from None
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return ZodResult(
        passed=proc.returncode == 0,
        exit_code=proc.returncode,
        output=output,
        command=cmd,
    )
