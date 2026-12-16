"""Shared fixtures (task R5).

The session-scoped ``pipeline_result`` fixture runs the full chain ONCE
(the diffextract stage alone takes ~30-60 s on the real FITS fixtures)
and every e2e/compatibility test asserts against its artifacts.

Zod validation availability (task R9): tests that need the Node/tsx
toolchain skip with a clear reason ONLY when services/web/node_modules
is genuinely absent - never silently.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from integration.config import IntegrationConfig, load_config
from integration.pipeline import PipelineResult, run_pipeline

INTEGRATION_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = INTEGRATION_ROOT / "config.example.yaml"
WEB_NODE_MODULES = INTEGRATION_ROOT.parent / "web" / "node_modules"


@pytest.fixture(scope="session")
def integration_root() -> Path:
    return INTEGRATION_ROOT


@pytest.fixture(scope="session")
def config_path() -> Path:
    return CONFIG_PATH


@pytest.fixture(scope="session")
def cfg(config_path: Path) -> IntegrationConfig:
    return load_config(config_path)


@pytest.fixture(scope="session")
def zod_toolchain_available() -> bool:
    """True when the web tsx toolchain exists on disk."""
    tsx = WEB_NODE_MODULES / "tsx" / "dist" / "cli.mjs"
    zod = WEB_NODE_MODULES / "zod"
    return tsx.is_file() and zod.is_dir()


@pytest.fixture(scope="session")
def require_zod(zod_toolchain_available: bool) -> bool:
    if not zod_toolchain_available:
        pytest.skip(
            "services/web/node_modules absent (tsx/zod) - run `npm install` "
            "in services/web first (task R9: never silently skip)"
        )
    return True


@pytest.fixture(scope="session")
def pipeline_result(cfg: IntegrationConfig, tmp_path_factory) -> PipelineResult:
    """One full chain run on the real fixtures (injected.fits + stack_5)."""
    out_dir = tmp_path_factory.mktemp("integration_out")
    return run_pipeline(cfg, out_dir=out_dir)


@pytest.fixture(scope="session")
def ground_truth(cfg: IntegrationConfig) -> dict:
    return json.loads(cfg.ground_truth.read_text(encoding="utf-8"))
