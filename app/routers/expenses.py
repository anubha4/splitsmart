from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import get_current_user
from app.database import get_db
from app.models import Expense, GroupMember, Split, User
from app.routers.groups import get_group_for_member
from app.schemas import ExpenseCreate, ExpenseOut
from app.services.splits import (
    SplitError,
    split_equal,
    split_exact,
    split_percentage,
)

router = APIRouter(prefix="/groups/{group_id}/expenses", tags=["expenses"])


def calculate_shares(data: ExpenseCreate, member_ids: list[int]) -> dict[int, int]:
    """Turn the request into {user_id: share_in_paise}."""
    entries = data.splits
    user_ids = [e.user_id for e in entries]
    if len(user_ids) != len(set(user_ids)):
        raise SplitError("A person appears more than once in splits")

    if data.split_type == "equal":
        participants = user_ids or member_ids
        return split_equal(data.amount_paise, participants)

    if data.split_type == "exact":
        if any(e.amount_paise is None for e in entries):
            raise SplitError("Every split needs amount_paise for an exact split")
        return split_exact(data.amount_paise, {e.user_id: e.amount_paise for e in entries})

    # percentage
    if any(e.percentage is None for e in entries):
        raise SplitError("Every split needs a percentage for a percentage split")
    return split_percentage(data.amount_paise, {e.user_id: e.percentage for e in entries})


@router.post("", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED)
def add_expense(
    group_id: int,
    data: ExpenseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_group_for_member(group_id, current_user, db)  # 404 / 403 checks

    member_ids = list(
        db.scalars(select(GroupMember.user_id).where(GroupMember.group_id == group_id))
    )
    paid_by = data.paid_by or current_user.id
    if paid_by not in member_ids:
        raise HTTPException(status_code=400, detail="Payer is not a member of this group")

    try:
        shares = calculate_shares(data, member_ids)
    except SplitError as error:
        raise HTTPException(status_code=400, detail=str(error))

    outsiders = [uid for uid in shares if uid not in member_ids]
    if outsiders:
        raise HTTPException(
            status_code=400, detail=f"Users {outsiders} are not members of this group"
        )

    # One transaction: the expense and all its splits are saved together, or not at all.
    expense = Expense(
        group_id=group_id,
        paid_by=paid_by,
        description=data.description,
        amount_paise=data.amount_paise,
        split_type=data.split_type,
    )
    expense.splits = [Split(user_id=uid, share_paise=share) for uid, share in shares.items()]
    db.add(expense)
    db.commit()
    db.refresh(expense)
    return expense


@router.get("", response_model=list[ExpenseOut])
def list_expenses(
    group_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_group_for_member(group_id, current_user, db)

    stmt = (
        select(Expense)
        .where(Expense.group_id == group_id)
        .options(selectinload(Expense.splits))  # loads all splits in 1 extra query (no N+1)
        .order_by(Expense.created_at.desc(), Expense.id.desc())
        .offset(skip)
        .limit(limit)
    )
    return db.scalars(stmt).all()
