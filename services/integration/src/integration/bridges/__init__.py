"""Boundary bridges between the frozen science services (task R2).

Each bridge maps one module's output onto the next module's input
contract using the sibling's own documented field names. The
compatibility report (``src/integration/compatibility.py``) records
every mapping as direct / mapped / synthesized / dropped / gap, and
every non-direct row is either resolved in a bridge or listed in
TODO.md (E2 policy: never guess silently into a parent schema).

Bridges never re-implement sibling logic: feature hashing reuses
``anomaly.feature_hash.compute_feature_hash``, evidence hashing reuses
anomaly's canonical JSON hasher, candidate/crossmatch/triage inputs are
validated by the siblings' OWN loaders at the boundary, and the web
record is validated by the REAL zod schema through tsx (task R9).
"""

from integration.bridges.anomaly_models import (
    SCENARIO_SCORES,
    write_embeddings,
    write_model_fixtures,
)
from integration.bridges.diff_to_anomaly import (
    BridgeError,
    build_detection_input,
    build_features,
    compute_bridge_feature_hash,
    lightcurve_summary,
    synthesize_lightcurve,
)
from integration.bridges.to_candidate import assemble_candidate_record, compute_evidence_hash
from integration.bridges.to_crossmatch import (
    CANDIDATE_ID_PREFIX,
    candidate_id_for,
    build_crossmatch_candidate_record,
    ensure_catalog_fixtures,
    materialize_catalog_fixtures,
)
from integration.bridges.to_triage import (
    build_triage_candidate,
    build_triage_crossmatch,
)
from integration.bridges.adapter_to_diffextract import (
    AdapterAlertExposures,
    AdapterStepResult,
    load_alert_exposures,
)

__all__ = [
    "AdapterAlertExposures",
    "AdapterStepResult",
    "BridgeError",
    "CANDIDATE_ID_PREFIX",
    "SCENARIO_SCORES",
    "assemble_candidate_record",
    "build_crossmatch_candidate_record",
    "build_detection_input",
    "build_features",
    "build_triage_candidate",
    "build_triage_crossmatch",
    "candidate_id_for",
    "compute_bridge_feature_hash",
    "compute_evidence_hash",
    "ensure_catalog_fixtures",
    "lightcurve_summary",
    "load_alert_exposures",
    "materialize_catalog_fixtures",
    "synthesize_lightcurve",
    "write_embeddings",
    "write_model_fixtures",
]
