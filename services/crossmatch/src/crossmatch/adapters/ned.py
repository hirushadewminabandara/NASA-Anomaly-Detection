"""NED adapter (parent section 3.7 catalog table).

Aggregator catalog: NED collects extragalactic objects and literature
identities. Parent section 3.7 rule enforced by the engine (not here):
NED contributes no additional independent likelihood when its underlying
source catalog is already present in the candidate's evidence set.

Matches from NED that are extended/galaxy morphology route to the
HOST_OR_RELATED_OBJECT hypothesis by default (engine.derive_hypothesis);
fixtures may override with an explicit ``hypothesis`` field.
"""

from __future__ import annotations

from crossmatch.adapters import FixtureCatalogAdapter


class NedAdapter(FixtureCatalogAdapter):
    catalog = "ned"
    display_name = "NED"