"""How small a rank correlation the real test could detect."""

import math

# Two-sided test at the 95% level, with an 80% chance of detecting a real effect.
Z_CONFIDENCE = 1.959964
Z_POWER = 0.841621
# A rank correlation is slightly less precise than an ordinary one (Fieller, 1957).
RANK_FACTOR = 1.06


def smallest_detectable_correlation(reports: int, information_share: float = 1.0) -> float:
    """The smallest correlation with an 80% chance of being detected.

    `information_share` is 1 if all reports are independent, and 0.5 if shared dates
    halve the information. Uses Fisher's approximation for correlations.
    """
    effective = reports * information_share
    if effective <= 3:
        raise ValueError("Too few reports to calculate anything")
    return math.tanh((Z_CONFIDENCE + Z_POWER) * math.sqrt(RANK_FACTOR / (effective - 3)))
