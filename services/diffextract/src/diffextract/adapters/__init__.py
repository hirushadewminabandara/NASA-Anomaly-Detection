"""Fixture adapters for the diffextract scaffold (Phase 2).

Fixture-backed only (task scope): reads the synthetic FITS fixtures
under tests/fixtures/exposures/ and builds typed ExposureInput objects.
Typed errors only - a missing or malformed FITS raises FixtureNotFound /
FixtureInvalidError, never a bare OSError (task Step 1.3).
"""

from diffextract.adapters.fixture_images import (
    AdapterError,
    FixtureInvalidError,
    FixtureNotFound,
    load_exposure,
    load_reference_stack,
)

__all__ = [
    "AdapterError",
    "FixtureInvalidError",
    "FixtureNotFound",
    "load_exposure",
    "load_reference_stack",
]
