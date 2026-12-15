"""Shared fixtures for the crossmatch test suite.

Fixtures under tests/fixtures/ are authoritative (Phase 1 section 3):
tests never hit the network; adapters read recorded responses only.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from crossmatch.config import CrossmatchConfig

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE_DIR = ROOT / "tests" / "fixtures" / "candidates"
CONFIG_PATH = ROOT / "config.example.yaml"

CONFIRMED_ID = "019b20b2-7356-7f4c-9bd3-35c1d10c812f"
NOMATCH_ID = "019b20b2-7356-7f4c-9bd3-35c1d10c8199"
AMBIGUOUS_ID = "019b20b2-7356-7f4c-9bd3-35c1d10c8142"
MOVER_ID = "019b20b2-7356-7f4c-9bd3-35c1d10c8177"


def candidate_path(candidate_id: str) -> Path:
    return CANDIDATE_DIR / f"{candidate_id}.json"


def load_config_with_fixture_dir(staging_root: Path) -> CrossmatchConfig:
    """Load config.example.yaml with fixture_dir rewritten to
    ``<staging_root>/catalogs`` (for adapter tests that stage the fixture
    tree in tmp_path via shutil.copytree)."""
    text = CONFIG_PATH.read_text(encoding="utf-8")
    marker = "fixture_dir: tests/fixtures/catalogs"
    assert marker in text, "config.example.yaml fixture_dir line changed; update the test helper"
    text = text.replace(marker, f"fixture_dir: {(staging_root / 'catalogs').as_posix()}")
    tmp_config = staging_root.parent / "config-rewritten.yaml"
    tmp_config.write_text(text, encoding="utf-8")
    return CrossmatchConfig.load(tmp_config)


@pytest.fixture(scope="session")
def config() -> CrossmatchConfig:
    return CrossmatchConfig.load(CONFIG_PATH)