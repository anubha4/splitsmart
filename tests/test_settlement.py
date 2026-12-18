import random

from app.services.settlement import net_balances, simplify_debts


def apply_payments(balances, payments):
    """Pretend everyone pays; return the balances afterwards."""
    result = dict(balances)
    for payer, receiver, amount in payments:
        result[payer] += amount
        result[receiver] -= amount
    return result


def test_net_balances_sum_to_zero():
    paid = {1: 10000, 2: 9000}
    owed = {1: 8334, 2: 7333, 3: 3333}
    balances = net_balances(paid, owed, [1, 2, 3])
    assert balances == {1: 1666, 2: 1667, 3: -3333}
    assert sum(balances.values()) == 0


def test_simple_chain_becomes_single_payment():
    # A owes B 500 and B owes C 500  ->  A just pays C 500
    balances = {1: -500, 2: 0, 3: 500}
    assert simplify_debts(balances) == [(1, 3, 500)]


def test_everyone_settled_means_no_payments():
    assert simplify_debts({1: 0, 2: 0, 3: 0}) == []


def test_settlement_clears_every_balance_and_uses_few_payments():
    random.seed(7)
    for _ in range(300):
        n = random.randint(2, 8)
        values = [random.randint(-5000, 5000) for _ in range(n - 1)]
        values.append(-sum(values))  # force the total to be zero
        balances = {i + 1: v for i, v in enumerate(values)}

        payments = simplify_debts(balances)

        assert all(v == 0 for v in apply_payments(balances, payments).values())
        assert len(payments) <= n - 1
