"""Catalog adapter protocol and shared types (parent section 3.7, Phase 1 section 3).

The Phase 1 catalog adapters are QUERY-oriented (random-access catalog lookups
returning terminal evidence states and match candidates), which is a different
contract from the ingestion ``DataSource`` protocol. They are deliberately NOT
built on it.

Typed models use stdlib dataclasses + Enum (requirement R9). Justification:
the module's inputs are internally generated candidate records and recorded
fixture files, not untrusted wire data, so explicit loader validation keeps
the dependency surface at PyYAML only. See README.md.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


class CoverageState(str, enum.Enum):
    """Per-catalog evidence state, parent section 3.7 enum (verbatim)."""

    MATCHED = "MATCHED"
    NO_MATCH_WITHIN_COVERAGE = "NO_MATCH_WITHIN_COVERAGE"
    OUTSIDE_FOOTPRINT = "OUTSIDE_FOOTPRINT"
    MASKED_OR_SHALLOW = "MASKED_OR_SHALLOW"
    BELOW_LOCAL_DEPTH = "BELOW_LOCAL_DEPTH"
    STALE_SNAPSHOT = "STALE_SNAPSHOT"
    QUERY_FAILED = "QUERY_FAILED"
    NOT_QUERIED = "NOT_QUERIED"


#: Terminal states carry a terminal, versioned result. NOT_QUERIED is the only
#: non-terminal state. QUERY_FAILED is terminal but blocks unidentified
#: eligibility (parent section 3.7 condition 2; Phase 1 Appendix B.1 drives
#: QUERY_FAILED/INCOMPLETE_EVIDENCE to EVIDENCE_STALE at retry/age caps).
TERMINAL_COVERAGE_STATES: frozenset[CoverageState] = frozenset(
    state for state in CoverageState if state is not CoverageState.NOT_QUERIED
)

#: States whose coverage information counts toward coverage utility
#: (a match, or a genuine no-match inside adequate coverage).
INFORMATIVE_COVERAGE_STATES: frozenset[CoverageState] = frozenset(
    {CoverageState.MATCHED, CoverageState.NO_MATCH_WITHIN_COVERAGE}
)


class Morphology(str, enum.Enum):
    """Source morphology class used for aperture and hypothesis routing."""

    POINT = "POINT"
    STAR = "STAR"
    EXTENDED = "EXTENDED"
    GALAXY = "GALAXY"


class Hypothesis(str, enum.Enum):
    """Parent section 3.7 hypothesis set (verbatim)."""

    NO_COUNTERPART = "NO_COUNTERPART"
    SAME_ASTROPHYSICAL_OBJECT = "SAME_ASTROPHYSICAL_OBJECT"
    KNOWN_TRANSIENT = "KNOWN_TRANSIENT"
    HOST_OR_RELATED_OBJECT = "HOST_OR_RELATED_OBJECT"
    FOREGROUND_BACKGROUND = "FOREGROUND_BACKGROUND"
    CHANCE_ALIGNMENT = "CHANCE_ALIGNMENT"
    KNOWN_SOLAR_SYSTEM_OBJECT = "KNOWN_SOLAR_SYSTEM_OBJECT"


@dataclass(frozen=True)
class PositionCovariance:
    """Symmetric 2x2 covariance in arcsec^2.

    Interpretation note (recorded in TODO.md): parent section 4.5 gives
    ``covariance_arcsec2`` as a 3-element array without stating the ordering.
    This module declares the flattened lower-triangular symmetric order
    ``[var_ra, cov_ra_dec, var_dec]``.
    """

    var_ra_arcsec2: float
    cov_ra_dec_arcsec2: float
    var_dec_arcsec2: float

    @classmethod
    def from_triplet(cls, triplet: list[float] | tuple[float, ...]) -> "PositionCovariance":
        if len(triplet) != 3:
            raise ValueError(f"covariance_arcsec2 must have exactly 3 entries, got {len(triplet)}")
        var_ra, cov_ra_dec, var_dec = (float(v) for v in triplet)
        for name, value in (("var_ra", var_ra), ("var_dec", var_dec)):
            if value <= 0.0:
                raise ValueError(f"covariance_arcsec2 {name} must be positive, got {value}")
        if abs(cov_ra_dec) ** 2 > var_ra * var_dec + 1e-18:
            raise ValueError("covariance_arcsec2 is not positive semi-definite")
        return cls(var_ra, cov_ra_dec, var_dec)

    def as_matrix(self) -> tuple[tuple[float, float], tuple[float, float]]:
        return (
            (self.var_ra_arcsec2, self.cov_ra_dec_arcsec2),
            (self.cov_ra_dec_arcsec2, self.var_dec_arcsec2),
        )

    def determinant(self) -> float:
        return self.var_ra_arcsec2 * self.var_dec_arcsec2 - self.cov_ra_dec_arcsec2 ** 2


@dataclass(frozen=True)
class CandidatePosition:
    """Candidate sky position propagated into the catalog query."""

    ra_deg: float
    dec_deg: float
    covariance: PositionCovariance
    epoch_mjd_tdb: float


@dataclass(frozen=True)
class QueryConstraints:
    """Optional query constraints. Phase 1 uses bands/filters plus the
    candidate id (fixture addressing: <catalog>_<candidate_id>.json).

    ``designation`` is additive (Phase 2 Option B): the MPC live adapter
    resolves the candidate object by designation when available (parent
    3.2 single-object API). The default keeps every existing construction
    valid; fixture adapters ignore it; the engine does not yet wire a
    designation from the candidate record (documented follow-up)."""

    filters: tuple[str, ...] = ()
    max_results: int | None = None
    candidate_id: str = ""
    designation: str = ""


@dataclass(frozen=True)
class CatalogMatch:
    """One catalog source returned inside the search aperture.

    Proper motion is never defaulted to zero: a null ``pmra_mas_yr`` /
    ``pmdec_mas_yr`` means "missing", and the epoch propagator holds the
    position at the catalog epoch with inflated uncertainty instead
    (parent section 3.7 normalization rule).
    """

    catalog_object_id: str
    ra_deg: float
    dec_deg: float
    position_covariance: PositionCovariance
    morphology: Morphology
    mag: float | None = None
    mag_band: str | None = None
    ref_epoch: float | None = None  # Julian years since J2000 (e.g. Gaia DR4: 2017.5)
    pmra_mas_yr: float | None = None  # mu_alpha* = mu_alpha cos(dec); no second cos factor
    pmdec_mas_yr: float | None = None
    pmra_err_mas_yr: float | None = None
    pmdec_err_mas_yr: float | None = None
    parallax_mas: float | None = None
    parallax_err_mas: float | None = None
    radial_velocity_kms: float | None = None
    radial_velocity_err_kms: float | None = None
    r90_arcsec: float | None = None  # 90% light radius for extended sources
    hypothesis: Hypothesis | None = None  # fixture-declared; engine derives a default when absent
    extra: dict = field(default_factory=dict)  # catalog-specific extras (aliases, type, ephemeris, ...)


@dataclass(frozen=True)
class CatalogQueryResult:
    """Terminal query result for one catalog (R1/R5)."""

    catalog: str  # config key, e.g. "gaia_dr4"
    display_name: str
    release: str
    coverage_state: CoverageState
    matches: tuple[CatalogMatch, ...]
    local_depth_mag: float | None = None
    retrieved_at: str | None = None
    query_manifest_uri: str = ""  # deterministic fixture URI (see TODO.md gap on s3:// scheme)
    response_sha256: str = ""  # SHA-256 of the fixture file bytes
    footprint: dict = field(default_factory=dict)
    error: str | None = None


@runtime_checkable
class CatalogAdapter(Protocol):
    """Query-oriented catalog adapter (R1).

    Distinct from the ingestion ``DataSource`` contract: adapters answer
    positional queries against a recorded catalog snapshot and return a
    terminal coverage state plus match candidates. No adapter performs
    network access; fixtures are authoritative.
    """

    catalog: str
    display_name: str

    def query(
        self,
        position: CandidatePosition,
        radius_arcsec: float,
        epoch_mjd_tdb: float,
        constraints: QueryConstraints,
    ) -> CatalogQueryResult:
        """Return terminal evidence for one catalog at one position."""
        ...

    def search_radius_arcsec(self, position: CandidatePosition, constraints: QueryConstraints) -> float:
        """Retrieval aperture per parent section 3.7 (config default for most catalogs)."""
        ...