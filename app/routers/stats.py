from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Expense, GroupMember, Split, User
from app.routers.groups import get_group_for_member
from app.schemas import GroupStatsOut, MemberStats

router = APIRouter(prefix="/groups/{group_id}", tags=["stats"])


@router.get("/stats", response_model=GroupStatsOut)
def group_stats(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Totals for a group: how much was spent, and who paid / owes what share."""
    get_group_for_member(group_id, current_user, db)

    members = db.execute(
        select(User.id, User.name)
        .join(GroupMember, GroupMember.user_id == User.id)
        .where(GroupMember.group_id == group_id)
        .order_by(User.id)
    ).all()

    paid = dict(
        db.execute(
            select(Expense.paid_by, func.sum(Expense.amount_paise))
            .where(Expense.group_id == group_id)
            .group_by(Expense.paid_by)
        ).all()
    )
    shares = dict(
        db.execute(
            select(Split.user_id, func.sum(Split.share_paise))
            .join(Expense, Expense.id == Split.expense_id)
            .where(Expense.group_id == group_id)
            .group_by(Split.user_id)
        ).all()
    )
    total, count = db.execute(
        select(func.coalesce(func.sum(Expense.amount_paise), 0), func.count())
        .where(Expense.group_id == group_id)
    ).one()
    largest = db.scalars(
        select(Expense)
        .where(Expense.group_id == group_id)
        .order_by(Expense.amount_paise.desc(), Expense.id)
        .limit(1)
    ).first()

    return GroupStatsOut(
        total_spent_paise=total,
        expense_count=count,
        members=[
            MemberStats(
                user_id=user_id,
                name=name,
                paid_paise=paid.get(user_id, 0),
                share_paise=shares.get(user_id, 0),
            )
            for user_id, name in members
        ],
        largest_expense=largest,
    )
