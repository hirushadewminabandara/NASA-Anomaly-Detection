"""P0-P3 queue tier assignment (parent section 3.6, Phase 2 R4).

    P0: priority >= p0        (default 0.85)
    P1: priority >= p1        (default 0.70)
    P2: priority >= p2        (default 0.50)
    P3: otherwise             (< 0.50)

Boundaries come from config queue_boundaries (provisional queue-service
objectives per Appendix B.6, not science truths). ``priority`` is assumed to
be already clipped to [0, 1] by priority.compute_priority; this function is
pure and does not re-clip. Exact-boundary behaviour (>=) is what the
acceptance-criteria boundary tests assert.
"""

from __future__ import annotations

from triage.config import QueueBoundaries


def assign_queue_tier(priority: float, boundaries: QueueBoundaries) -> str:
    """Return "P0".."P3" for a clipped priority under the config boundaries."""
    if priority >= boundaries.p0:
        return "P0"
    if priority >= boundaries.p1:
        return "P1"
    if priority >= boundaries.p2:
        return "P2"
    return "P3"