"""Pure split-calculation logic. No database here, so it is easy to unit test.

All money is in integer paise (Rs 100.50 = 10050).
"""
from decimal import Decimal


class SplitError(ValueError):
    """Raised when the split request does not add up."""


def split_equal(total: int, user_ids: list[int]) -> dict[int, int]:
    """Split `total` equally. Leftover paise go one-by-one to the first users,
    so the shares always add up to exactly `total`."""
    if not user_ids:
        raise SplitError("At least one person is needed for the split")
    base, remainder = divmod(total, len(user_ids))
    return {
        uid: base + (1 if index < remainder else 0)
        for index, uid in enumerate(user_ids)
    }


def split_exact(total: int, amounts: dict[int, int]) -> dict[int, int]:
    """Each person's amount is given. They must add up to `total`."""
    if not amounts:
        raise SplitError("At least one person is needed for the split")
    if sum(amounts.values()) != total:
        raise SplitError(
            f"Exact amounts add up to {sum(amounts.values())} paise, expected {total}"
        )
    return dict(amounts)


def split_percentage(total: int, percentages: dict[int, Decimal]) -> dict[int, int]:
    """Percentages must add up to 100. Rounding is done with the
    'largest remainder' method so the shares add up to exactly `total`."""
    if not percentages:
        raise SplitError("At least one person is needed for the split")
    if sum(percentages.values()) != Decimal(100):
        raise SplitError(f"Percentages add up to {sum(percentages.values())}, expected 100")

    raw = {uid: Decimal(total) * pct / Decimal(100) for uid, pct in percentages.items()}
    shares = {uid: int(value) for uid, value in raw.items()}  # round down
    leftover = total - sum(shares.values())

    # give the leftover paise to the people with the biggest fractional parts
    by_fraction = sorted(raw, key=lambda uid: (raw[uid] - shares[uid], -uid), reverse=True)
    for uid in by_fraction[:leftover]:
        shares[uid] += 1
    return shares
