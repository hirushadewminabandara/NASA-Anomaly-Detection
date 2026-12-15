"""2MASS adapter (parent section 3.7 catalog table).

Near-infrared photometric reference. Member of the ``ir_pair`` dependency
group with AllWISE (shared infrared survey systematics); the engine handles
the group combination, this adapter only supplies terminal evidence.

2MASS records carry no proper motion in the Phase 1 fixture schema, so the
epoch propagator holds their positions at the catalog epoch with the
configured missing-PM inflation (epoch.py).
"""

from __future__ import annotations

from crossmatch.adapters import FixtureCatalogAdapter


class TwoMassAdapter(FixtureCatalogAdapter):
    catalog = "twomass"
    display_name = "2MASS"