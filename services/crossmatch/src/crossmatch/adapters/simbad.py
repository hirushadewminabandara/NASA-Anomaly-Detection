"""SIMBAD adapter (parent section 3.7 catalog table).

Aggregator catalog: SIMBAD collects identified objects of all types. Same
engine-enforced aggregator rule as NED (dependency_groups.py): no additional
independent likelihood when the underlying source catalog already matched.

SIMBAD matches route to SAME_ASTROPHYSICAL_OBJECT by default for point
sources and HOST_OR_RELATED_OBJECT for galaxy/extended morphology
(engine.derive_hypothesis); fixtures may override explicitly.
"""

from __future__ import annotations

from crossmatch.adapters import FixtureCatalogAdapter


class SimbadAdapter(FixtureCatalogAdapter):
    catalog = "simbad"
    display_name = "SIMBAD"