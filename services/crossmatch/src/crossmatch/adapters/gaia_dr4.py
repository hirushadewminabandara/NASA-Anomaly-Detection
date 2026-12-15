"""Gaia DR4 adapter (parent section 3.7 catalog table).

Astrometric reference catalog. Two Gaia-specific rules from parent
section 3.7 are enforced here:

  * The epoch is READ from ``ref_epoch``, never inferred. Known releases
    carry documented reference epochs: DR4 -> J2017.5, DR3 -> J2016.0.
    A MATCHED fixture for a known release must carry a consistent
    ``ref_epoch``; the adapter raises FixtureError otherwise.
  * Null proper motion stays null (never zero); the epoch propagator
    handles the inflation (epoch.py).
"""

from __future__ import annotations

from typing import Any

from crossmatch.adapters import FixtureCatalogAdapter, FixtureError

#: Documented Gaia reference epochs (Julian years since J2000), parent 3.7.
RELEASE_REFERENCE_EPOCHS: dict[str, float] = {
    "DR4": 2017.5,
    "DR3": 2016.0,
}


class GaiaDR4Adapter(FixtureCatalogAdapter):
    catalog = "gaia_dr4"
    display_name = "Gaia"

    def _validate_fixture(self, raw: dict[str, Any], path: Any) -> None:
        super()._validate_fixture(raw, path)
        release = str(raw.get("release", ""))
        expected_epoch = RELEASE_REFERENCE_EPOCHS.get(release)
        if raw.get("coverage_state") == "MATCHED":
            for i, match in enumerate(raw.get("matches") or []):
                ref_epoch = match.get("ref_epoch")
                if ref_epoch is None:
                    raise FixtureError(
                        f"{path}: Gaia match #{i} missing ref_epoch - the Gaia "
                        "epoch is read, not inferred (parent section 3.7)"
                    )
                if expected_epoch is not None and abs(float(ref_epoch) - expected_epoch) > 1e-9:
                    raise FixtureError(
                        f"{path}: Gaia match #{i} ref_epoch {ref_epoch} inconsistent "
                        f"with release {release} (documented J{expected_epoch})"
                    )