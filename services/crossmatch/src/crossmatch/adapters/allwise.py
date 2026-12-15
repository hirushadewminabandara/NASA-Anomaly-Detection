"""AllWISE adapter (parent section 3.7 catalog table).

Mid-infrared photometric reference. Member of the ``ir_pair`` dependency
group with 2MASS; the engine handles the group combination, this adapter
only supplies terminal evidence.
"""

from __future__ import annotations

from crossmatch.adapters import FixtureCatalogAdapter


class AllwiseAdapter(FixtureCatalogAdapter):
    catalog = "allwise"
    display_name = "AllWISE"