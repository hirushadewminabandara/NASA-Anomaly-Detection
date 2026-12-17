"""ASTRA exoplanet transit discovery track scaffold (Phase 2 Tract 5).

Standalone package: MAST product access (fixture-backed), preprocessing,
BLS/TLS transit search, hard vetting, vetting classifier scaffold, registry
crossmatch, and TransitCandidate emit in the parent section 4.8 schema.

Authoritative spec: ASTRA_Implementation_Architecture.md section 3.8
(algorithms/thresholds) and section 4.8 (TransitCandidate schema); identity
rules from section 4.1. Decision record: PHASE2_EXOPLANET_SCOPE.md (D1-D11).

This package does NOT import services/persistence (D9/D10 - a future tract
wires it). It is fully offline: synthetic fixtures only, no network at test
time, and astroquery/lightkurve/transitleastsquares are never imported.
"""

__version__ = "0.1.0"

__all__ = ["__version__"]