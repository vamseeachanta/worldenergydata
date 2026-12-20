"""Repair or reject impossible principal dimensions from digitised sources.

The 2011 pipelay poster was digitised with some rows shifted one column: a
water-depth or similar figure landed in the length column, the true length in
the beam column and the true beam in the draft column. Four published lengths
confirm the pattern (Seven Oceans 157.3 m, Seven Seas 153.2 m, Seven Navica
108.5 m, Deep Blue 206.5 m).
"""

from __future__ import annotations

import math
from typing import Optional

Dimensions = tuple[Optional[float], Optional[float], Optional[float]]

#: No ship or barge is longer. The longest hull in the table is 382 m.
MAX_LOA_M = 450.0
MIN_LOA_M = 10.0
#: A "beam" at least this long, next to an impossible length, is the length.
_SHIFTED_LOA_MIN_M = 60.0


def repair_dimensions(
    loa: Optional[float], beam: Optional[float], draft: Optional[float]
) -> Dimensions:
    """Return length, beam and draft in metres, with bad values removed.

    A shifted row is moved back one column, which leaves its draft unknown.
    Anything else out of range becomes ``None``: no value is estimated.
    A missing (NaN) or non-positive dimension is unknown.
    """
    loa, beam, draft = (
        None if value is None or not (value > 0 and math.isfinite(value)) else value
        for value in (loa, beam, draft)
    )
    if loa is not None and loa > MAX_LOA_M:
        shifted = (
            beam is not None
            and draft is not None
            and _SHIFTED_LOA_MIN_M <= beam <= MAX_LOA_M
            and draft < beam
        )
        loa, beam, draft = (beam, draft, None) if shifted else (None, beam, draft)
    elif loa is not None and loa < MIN_LOA_M:
        # The same misread row supplied the beam.
        loa = beam = None
    if loa is not None and beam is not None and beam >= loa:
        beam = None
    if beam is not None and draft is not None and draft >= beam:
        # Neither figure can be trusted when the draft exceeds the beam.
        beam = draft = None
    return loa, beam, draft
