"""AC1 queue-tier tests (task R4): exact boundaries 0.85 / 0.70 / 0.50 / 0.49."""
from __future__ import annotations

from dataclasses import replace

from triage.queue_tier import assign_queue_tier


def test_exact_boundaries(config):
    b = config.queue_boundaries
    assert assign_queue_tier(0.85, b) == "P0"
    assert assign_queue_tier(0.8499, b) == "P1"
    assert assign_queue_tier(0.70, b) == "P1"
    assert assign_queue_tier(0.6999, b) == "P2"
    assert assign_queue_tier(0.50, b) == "P2"
    assert assign_queue_tier(0.49, b) == "P3"


def test_extremes(config):
    b = config.queue_boundaries
    assert assign_queue_tier(0.0, b) == "P3"
    assert assign_queue_tier(1.0, b) == "P0"


def test_boundaries_come_from_config(config):
    """R12/T1: tier edges are config values, not literals in the module."""
    custom = replace(config.queue_boundaries, p0=0.95)
    assert assign_queue_tier(0.92, custom) == "P1"
    assert assign_queue_tier(0.95, custom) == "P0"


def test_no_reclip(config):
    """assign_queue_tier is pure; clipping is compute_priority's job."""
    b = config.queue_boundaries
    assert assign_queue_tier(1.5, b) == "P0"
    assert assign_queue_tier(-0.5, b) == "P3"


def test_identity_tier_boundaries_do_not_leak(config):
    """App. B.5 identity tiers (0.10/0.90/0.995) are a separate axis;
    queue assignment never consults them (AC4 of test_queue_tier in the
    task: 'Appendix B.5 boundary checks if any tier interacts')."""
    assert config.identity_tier_boundaries.confirmed == 0.995
    assert assign_queue_tier(0.995, config.queue_boundaries) == "P0"
    assert assign_queue_tier(0.10, config.queue_boundaries) == "P3"