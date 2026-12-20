"""PRO-142 rule 5: break-even with no cheaper batch size is refused, with the reason.

Hand calculation (synthetic): mobilization 0 USD, day rate 10 USD/day, first well
20 days, learning factor 1.0 (no learning).
    Standalone N wells = N * (0 + 10 * 20) = 200 N.
    Batch N wells = 0 + 10 * (20 * N) = 200 N.
    Batch is never strictly cheaper, so no break-even exists. Main returned 1, which
    reads as "batching pays from one well".
With mobilization 100 USD: N = 2 gives batch 100 + 400 = 500 < standalone 2 * 300 = 600.
"""

import pytest

from worldenergydata.drilling.batch_economics.economics import (
    BatchDrillingEconomics,
    NoBreakEvenError,
)


def test_no_break_even_is_refused_with_reason():
    with pytest.raises(NoBreakEvenError, match="no batch size from 1 to 200 wells"):
        BatchDrillingEconomics().break_even_n_wells(0.0, 10.0, 20.0, 1.0)


def test_break_even_found_is_returned():
    assert BatchDrillingEconomics().break_even_n_wells(100.0, 10.0, 20.0, 1.0) == 2
