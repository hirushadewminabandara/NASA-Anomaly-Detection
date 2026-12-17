"""ASTRA discovery-report, export, and naming scaffold (Phase 2 Tract 7).

Standalone scaffold for the parent §9 reporting workflow: the §4.6
discovery-report schema (verbatim), Appendix B.3 canonical JSON with
``package_sha256``, JSON / VOEvent 2.0 / minimal-PDF exports, the §9.2
internal-designation naming tool, the §2.9 report state machine, and the
§9.3 two-step sign-off discipline.

Standalone in this tract: no ``services/persistence`` import (D10), no real
registry submission (D11), no network at test time.
"""

__version__ = "0.1.0"

REPORT_SCHEMA_VERSION = "astra.discovery-report.v1"