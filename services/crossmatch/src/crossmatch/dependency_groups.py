"""Dependency groups and aggregator suppression (parent section 3.7).

Parent section 3.7: evidence inside a dependency group is not independent.
Within a group g, compute a joint counterpart hypothesis or a conservative
group likelihood ratio LR_g; fit dependency weights 0 <= w_g <= 1 on held-out
truth data, and combine in logit space:

    logit P(K|D) = logit(pi_K) + sum_g w_g * log(LR_g)

Scaffold choices (documented in README.md / TODO.md):
  * LR_g = max(member LRs) - conservative against double counting. The fitted
    product alternative is deferred to the calibration phase.
  * Aggregator rule: NED and SIMBAD contribute no additional independent
    likelihood when their underlying source catalog is already present. In
    the Phase 1 catalog set the underlying optical/IR survey catalogs are not
    required catalogs, so the operational rule is: an aggregator's log-LR
    contribution is zeroed when the aggregator matched AND at least one
    required non-aggregator catalog also matched the same candidate (the
    evidence is already counted through that catalog).
  * Single-catalog groups carry w_g = 1.0 unless configured otherwise.
"""

from __future__ import annotations

from dataclasses import dataclass

from crossmatch.likelihood import logit


@dataclass(frozen=True)
class DependencyGroup:
    name: str
    members: tuple[str, ...]
    weight: float  # w_g in [0, 1]; fitted on held-out truth, provisional here
    combine: str = "max"  # "max" (conservative scaffold) | "product" (deferred)

    def __post_init__(self) -> None:
        if not 0.0 <= self.weight <= 1.0:
            raise ValueError(f"dependency group weight must be in [0, 1], got {self.weight}")
        if self.combine not in ("max", "product"):
            raise ValueError(f"unknown combine mode {self.combine!r}")


def build_groups(groups_cfg: dict) -> dict[str, DependencyGroup]:
    groups: dict[str, DependencyGroup] = {}
    for name, spec in (groups_cfg or {}).items():
        members = tuple(spec.get("members", []))
        if not members:
            raise ValueError(f"dependency group {name} has no members")
        groups[name] = DependencyGroup(
            name=name,
            members=members,
            weight=float(spec.get("weight", 1.0)),
            combine=str(spec.get("combine", "max")),
        )
    return groups


def group_name_for(catalog: str, groups: dict[str, DependencyGroup]) -> str | None:
    for name, group in groups.items():
        if catalog in group.members:
            return name
    return None


def aggregator_suppressed(
    catalog: str,
    matched_catalogs: set[str],
    aggregators: set[str],
) -> bool:
    """True when ``catalog`` is an aggregator whose evidence is already counted.

    Rule (see module docstring): suppressed when the catalog is an aggregator,
    it matched, and some required non-aggregator catalog also matched.
    """
    if catalog not in aggregators:
        return False
    if catalog not in matched_catalogs:
        return False
    others = matched_catalogs - {catalog} - aggregators
    return len(others) > 0


def group_log_likelihood_ratios(
    catalog_log_lrs: dict[str, float],
    groups: dict[str, DependencyGroup],
    suppressed_catalogs: set[str],
) -> dict[str, float]:
    """Conservative per-group log LR. Groups without members contribute 0.

    ``catalog_log_lrs`` maps catalog key -> log(LR) for known-type matches
    (0.0 when a required catalog has no known-type match: neutral).
    """
    out: dict[str, float] = {}
    covered: set[str] = set()
    for name, group in groups.items():
        member_lrs = [
            catalog_log_lrs[c]
            for c in group.members
            if c in catalog_log_lrs and c not in suppressed_catalogs
        ]
        covered.update(group.members)
        if not member_lrs:
            out[name] = 0.0
            continue
        if group.combine == "max":
            out[name] = max(member_lrs)
        else:  # product (deferred path; kept for calibration-phase use)
            out[name] = sum(member_lrs)
    # Singleton catalogs not in any configured group.
    for catalog, log_lr in catalog_log_lrs.items():
        if catalog in covered or catalog in suppressed_catalogs:
            continue
        out[f"single:{catalog}"] = log_lr
    return out


def combine_known_logit(
    prior_known: float,
    group_log_lrs: dict[str, float],
    group_weights: dict[str, float],
) -> float:
    """logit P(K|D) = logit(pi_K) + sum_g w_g * log(LR_g).

    ``group_weights`` maps group key -> w_g; missing keys default to 1.0.
    """
    total = logit(prior_known)
    for key, log_lr in group_log_lrs.items():
        weight = group_weights.get(key, 1.0)
        total += weight * log_lr
    return total