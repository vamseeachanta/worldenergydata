"""The worked examples in the financial docstrings match the code (PRO-102)."""

import doctest

import numpy as np
import pytest

from worldenergydata.fieldecon.core import financial


@pytest.mark.parametrize("name", ["excel_like_mirr", "calculate_npv"])
def test_docstring_example_output_matches_the_code(name):
    func = getattr(financial, name)
    finder = doctest.DocTestFinder(recurse=False)
    (test,) = finder.find(func, name, globs={"np": np, name: func})
    runner = doctest.DocTestRunner(optionflags=doctest.NORMALIZE_WHITESPACE)
    result = runner.run(test, out=lambda _text: None)
    assert result.failed == 0


def test_monthly_npv_example_by_hand():
    rate = 1.10 ** (1 / 12) - 1
    cashflows = [-1000, 100, 200, 300, 400, 500]
    by_hand = sum(c / (1 + rate) ** i for i, c in enumerate(cashflows))
    assert financial.calculate_npv(np.array(cashflows), 0.10) == pytest.approx(by_hand)
    assert round(by_hand, 2) == 457.02
