"""Balances and debt simplification. Pure functions, no database.

All money is in integer paise.
"""
import heapq


def net_balances(
    paid: dict[int, int],
    owed: dict[int, int],
    member_ids: list[int],
    payments_made: dict[int, int] | None = None,
    payments_received: dict[int, int] | None = None,
) -> dict[int, int]:
    """net = paid - share + (money they paid back) - (money they received back).

    net > 0  -> the group owes this person money (creditor)
    net < 0  -> this person owes the group money (debtor)
    The sum of all balances is always 0.
    """
    made = payments_made or {}
    received = payments_received or {}
    return {
        uid: paid.get(uid, 0) - owed.get(uid, 0) + made.get(uid, 0) - received.get(uid, 0)
        for uid in member_ids
    }


def simplify_debts(balances: dict[int, int]) -> list[tuple[int, int, int]]:
    """Greedy settlement using two heaps.

    Repeatedly match the person who owes the most with the person who is owed
    the most, and settle min(owed, due). Every step clears at least one person,
    so there are at most n-1 payments. Time: O(n log n).

    Returns a list of (from_user, to_user, amount_paise).
    """
    # heapq is a min-heap, so we store negatives to pop the biggest first.
    creditors = [(-amount, uid) for uid, amount in balances.items() if amount > 0]
    debtors = [(amount, uid) for uid, amount in balances.items() if amount < 0]
    heapq.heapify(creditors)
    heapq.heapify(debtors)

    payments: list[tuple[int, int, int]] = []
    while creditors and debtors:
        neg_credit, creditor = heapq.heappop(creditors)
        neg_debt, debtor = heapq.heappop(debtors)
        credit, debt = -neg_credit, -neg_debt

        amount = min(credit, debt)
        payments.append((debtor, creditor, amount))

        if credit > amount:  # creditor still has money left to receive
            heapq.heappush(creditors, (-(credit - amount), creditor))
        if debt > amount:  # debtor still has money left to pay
            heapq.heappush(debtors, (-(debt - amount), debtor))
    return payments
