"""Pure wall-clock half-life retention decay functions for long-term memory."""

from __future__ import annotations

import math
from dataclasses import dataclass

SECONDS_PER_DAY = 86_400.0


@dataclass(frozen=True)
class DecayParams:
    episode_half_life_days: float = 14.0
    fact_half_life_days: float = 60.0
    reinforce_boost: float = 0.35
    freeze_threshold: float = 0.12


def compute_retention(
    *,
    base_strength: float,
    last_reinforced_ts: float,
    now_ts: float,
    half_life_days: float,
) -> float:
    """Pure exponential half-life retention score clamped to `[0.0, 2.0]`.

    Uses `retention = base_strength * 0.5 ** (elapsed_days / half_life_days)`.
    """
    if base_strength <= 0.0:
        return 0.0
    if half_life_days <= 0.0:
        return float(base_strength)
    elapsed_days = max(0.0, (now_ts - last_reinforced_ts) / SECONDS_PER_DAY)
    score = base_strength * math.pow(0.5, elapsed_days / half_life_days)
    return max(0.0, min(2.0, score))


def is_frozen(retention: float, freeze_threshold: float) -> bool:
    """Return True when a memory has decayed below the silent freeze threshold."""
    return retention < freeze_threshold


def reinforce_state(
    *,
    base_strength: float,
    last_reinforced_ts: float,
    now_ts: float,
    half_life_days: float,
    boost: float,
    max_strength: float = 2.0,
) -> tuple[float, float]:
    """Compute updated `(new_strength, new_last_reinforced_ts)` when a memory is recalled/repeated."""
    current = compute_retention(
        base_strength=base_strength,
        last_reinforced_ts=last_reinforced_ts,
        now_ts=now_ts,
        half_life_days=half_life_days,
    )
    updated = min(max_strength, max(current, 0.0) + max(0.0, boost))
    return updated, max(last_reinforced_ts, now_ts)
