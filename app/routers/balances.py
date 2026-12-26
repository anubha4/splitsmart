from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Expense, GroupMember, Payment, Split, User
from app.routers.groups import get_group_for_member
from app.schemas import BalanceOut, SettlementOut
from app.services.settlement import net_balances, simplify_debts

router = APIRouter(prefix="/groups/{group_id}", tags=["balances"])


def load_group_balances(group_id: int, db: Session) -> tuple[dict[int, int], dict[int, str]]:
    """Returns ({user_id: net_balance_paise}, {user_id: name}) for one group."""
    members = db.execute(
        select(User.id, User.name)
        .join(GroupMember, GroupMember.user_id == User.id)
        .where(GroupMember.group_id == group_id)
        .order_by(User.id)
    ).all()
    names = {user_id: name for user_id, name in members}

    # Aggregate queries: the database does the summing, not Python loops.
    paid = dict(
        db.execute(
            select(Expense.paid_by, func.sum(Expense.amount_paise))
            .where(Expense.group_id == group_id)
            .group_by(Expense.paid_by)
        ).all()
    )
    owed = dict(
        db.execute(
            select(Split.user_id, func.sum(Split.share_paise))
            .join(Expense, Expense.id == Split.expense_id)
            .where(Expense.group_id == group_id)
            .group_by(Split.user_id)
        ).all()
    )
    payments_made = dict(
        db.execute(
            select(Payment.from_user_id, func.sum(Payment.amount_paise))
            .where(Payment.group_id == group_id)
            .group_by(Payment.from_user_id)
        ).all()
    )
    payments_received = dict(
        db.execute(
            select(Payment.to_user_id, func.sum(Payment.amount_paise))
            .where(Payment.group_id == group_id)
            .group_by(Payment.to_user_id)
        ).all()
    )
    balances = net_balances(paid, owed, list(names), payments_made, payments_received)
    return balances, names


@router.get("/balances", response_model=list[BalanceOut])
def get_balances(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_group_for_member(group_id, current_user, db)
    balances, names = load_group_balances(group_id, db)
    return [
        BalanceOut(user_id=uid, name=names[uid], balance_paise=amount)
        for uid, amount in balances.items()
    ]


@router.get("/settle", response_model=list[SettlementOut])
def get_settlement(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_group_for_member(group_id, current_user, db)
    balances, names = load_group_balances(group_id, db)
    return [
        SettlementOut(
            from_user_id=payer,
            from_name=names[payer],
            to_user_id=receiver,
            to_name=names[receiver],
            amount_paise=amount,
        )
        for payer, receiver, amount in simplify_debts(balances)
    ]
