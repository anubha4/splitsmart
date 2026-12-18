from decimal import Decimal

import pytest

from app.services.splits import (
    SplitError,
    split_equal,
    split_exact,
    split_percentage,
)


def test_equal_split_shares_add_up_to_total():
    shares = split_equal(10000, [1, 2, 3])  # Rs 100 among 3 people
    assert sum(shares.values()) == 10000
    assert sorted(shares.values()) == [3333, 3333, 3334]


def test_equal_split_needs_at_least_one_person():
    with pytest.raises(SplitError):
        split_equal(100, [])


def test_exact_split_wrong_total_is_rejected():
    with pytest.raises(SplitError):
        split_exact(9000, {1: 5000, 2: 3000})


def test_exact_split_correct_total():
    assert split_exact(9000, {1: 5000, 2: 4000}) == {1: 5000, 2: 4000}


def test_percentage_split_must_add_up_to_100():
    with pytest.raises(SplitError):
        split_percentage(10000, {1: Decimal("50"), 2: Decimal("30")})


def test_percentage_split_rounding_keeps_exact_total():
    shares = split_percentage(
        10000, {1: Decimal("33.34"), 2: Decimal("33.33"), 3: Decimal("33.33")}
    )
    assert sum(shares.values()) == 10000
