from datetime import date, datetime, time, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.auth import get_current_user
from app.database import get_db
from app.models import Expense, Group, GroupMember, Split, User
from app.routers.groups import get_group_for_member
from app.schemas import ExpenseCreate, ExpenseOut
from app.services.currency import (
    RateServiceUnavailable,
    UnsupportedCurrency,
    convert_to_paise,
)
from app.services.splits import (
    SplitError,
    split_equal,
    split_exact,
    split_percentage,
)

router = APIRouter(prefix="/groups/{group_id}/expenses", tags=["expenses"])


def resolve_amount(data: ExpenseCreate) -> dict:
    """Work out the INR paise total (and conversion details for foreign currencies)."""
    currency = data.currency.upper()
    if currency == "INR":
        return {"total_paise": data.amount_paise, "currency": "INR",
                "original_amount_minor": None, "exchange_rate": None}

    if data.split_type == "exact":
        raise HTTPException(
            status_code=400,
            detail="Exact splits are only supported for INR expenses; use equal or percentage",
        )
    try:
        rate, paise = convert_to_paise(data.amount, currency)
    except UnsupportedCurrency as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except RateServiceUnavailable as error:
        raise HTTPException(status_code=502, detail=str(error)) from error

    original_minor = int((data.amount * 100).to_integral_value())
    return {"total_paise": paise, "currency": currency,
            "original_amount_minor": original_minor, "exchange_rate": rate}


def calculate_shares(
    data: ExpenseCreate, total_paise: int, member_ids: list[int]
) -> dict[int, int]:
    """Turn the request into {user_id: share_in_paise}."""
    entries = data.splits
    user_ids = [e.user_id for e in entries]
    if len(user_ids) != len(set(user_ids)):
        raise SplitError("A person appears more than once in splits")

    if data.split_type == "equal":
        participants = user_ids or member_ids
        return split_equal(total_paise, participants)

    if data.split_type == "exact":
        if any(e.amount_paise is None for e in entries):
            raise SplitError("Every split needs amount_paise for an exact split")
        return split_exact(total_paise, {e.user_id: e.amount_paise for e in entries})

    # percentage
    if any(e.percentage is None for e in entries):
        raise SplitError("Every split needs a percentage for a percentage split")
    return split_percentage(total_paise, {e.user_id: e.percentage for e in entries})


def validate_expense(
    data: ExpenseCreate, group_id: int, current_user: User, db: Session
) -> tuple[int, dict, dict[int, int]]:
    """Shared by create and edit. Returns (paid_by, amount_info, {user_id: share})."""
    member_ids = list(
        db.scalars(select(GroupMember.user_id).where(GroupMember.group_id == group_id))
    )
    paid_by = data.paid_by or current_user.id
    if paid_by not in member_ids:
        raise HTTPException(status_code=400, detail="Payer is not a member of this group")

    amount_info = resolve_amount(data)
    try:
        shares = calculate_shares(data, amount_info["total_paise"], member_ids)
    except SplitError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    outsiders = [uid for uid in shares if uid not in member_ids]
    if outsiders:
        raise HTTPException(
            status_code=400, detail=f"Users {outsiders} are not members of this group"
        )
    return paid_by, amount_info, shares


def get_expense_in_group(expense_id: int, group: Group, db: Session) -> Expense:
    expense = db.get(Expense, expense_id)
    if expense is None or expense.group_id != group.id:
        raise HTTPException(status_code=404, detail="Expense not found")
    return expense


def require_can_modify(expense: Expense, group: Group, user: User) -> None:
    """Only the person who paid, or the group's creator, may edit or delete."""
    if user.id not in (expense.paid_by, group.created_by):
        raise HTTPException(
            status_code=403,
            detail="Only the payer or the group creator can change this expense",
        )


@router.post("", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED)
def add_expense(
    group_id: int,
    data: ExpenseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_group_for_member(group_id, current_user, db)  # 404 / 403 checks
    paid_by, amount_info, shares = validate_expense(data, group_id, current_user, db)

    # One transaction: the expense and all its splits are saved together, or not at all.
    expense = Expense(
        group_id=group_id,
        paid_by=paid_by,
        description=data.description,
        amount_paise=amount_info["total_paise"],
        split_type=data.split_type,
        currency=amount_info["currency"],
        original_amount_minor=amount_info["original_amount_minor"],
        exchange_rate=amount_info["exchange_rate"],
    )
    expense.splits = [Split(user_id=uid, share_paise=share) for uid, share in shares.items()]
    db.add(expense)
    db.commit()
    db.refresh(expense)
    return expense


def escape_like(text: str) -> str:
    """Make %, _ and \\ in a search text match themselves instead of acting as wildcards."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


SORT_ORDERS = {
    "newest": (Expense.created_at.desc(), Expense.id.desc()),
    "oldest": (Expense.created_at.asc(), Expense.id.asc()),
    "amount_high": (Expense.amount_paise.desc(), Expense.id.desc()),
    "amount_low": (Expense.amount_paise.asc(), Expense.id.asc()),
}


@router.get("", response_model=list[ExpenseOut])
def list_expenses(
    group_id: int,
    response: Response,
    q: str | None = Query(None, max_length=100, description="Search in the description"),
    paid_by: int | None = Query(None, description="Only expenses paid by this user id"),
    min_amount_paise: int | None = Query(None, ge=0),
    max_amount_paise: int | None = Query(None, ge=0),
    date_from: date | None = Query(None, description="First day to include (YYYY-MM-DD, UTC)"),
    date_to: date | None = Query(None, description="Last day to include (YYYY-MM-DD, UTC)"),
    currency: str | None = Query(None, pattern="^[A-Za-z]{3}$"),
    split_type: Literal["equal", "exact", "percentage"] | None = None,
    sort: Literal["newest", "oldest", "amount_high", "amount_low"] = "newest",
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List expenses with optional filters. The X-Total-Count header holds how many match."""
    get_group_for_member(group_id, current_user, db)

    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from must not be after date_to")
    if (
        min_amount_paise is not None
        and max_amount_paise is not None
        and min_amount_paise > max_amount_paise
    ):
        raise HTTPException(status_code=422, detail="min_amount_paise must not exceed max_amount_paise")

    conditions = [Expense.group_id == group_id]
    if q:
        conditions.append(Expense.description.ilike(f"%{escape_like(q)}%", escape="\\"))
    if paid_by is not None:
        conditions.append(Expense.paid_by == paid_by)
    if min_amount_paise is not None:
        conditions.append(Expense.amount_paise >= min_amount_paise)
    if max_amount_paise is not None:
        conditions.append(Expense.amount_paise <= max_amount_paise)
    if date_from:
        conditions.append(
            Expense.created_at >= datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        )
    if date_to:  # include the whole last day
        next_day = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=timezone.utc)
        conditions.append(Expense.created_at < next_day)
    if currency:
        conditions.append(Expense.currency == currency.upper())
    if split_type:
        conditions.append(Expense.split_type == split_type)

    total = db.scalar(select(func.count()).select_from(Expense).where(*conditions))
    response.headers["X-Total-Count"] = str(total)

    stmt = (
        select(Expense)
        .where(*conditions)
        .options(selectinload(Expense.splits))  # loads all splits in 1 extra query (no N+1)
        .order_by(*SORT_ORDERS[sort])
        .offset(skip)
        .limit(limit)
    )
    return db.scalars(stmt).all()


@router.put("/{expense_id}", response_model=ExpenseOut)
def edit_expense(
    group_id: int,
    expense_id: int,
    data: ExpenseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Replace an expense completely (same body as creating one)."""
    group = get_group_for_member(group_id, current_user, db)
    expense = get_expense_in_group(expense_id, group, db)
    require_can_modify(expense, group, current_user)
    paid_by, amount_info, shares = validate_expense(data, group_id, current_user, db)

    expense.paid_by = paid_by
    expense.description = data.description
    expense.amount_paise = amount_info["total_paise"]
    expense.split_type = data.split_type
    expense.currency = amount_info["currency"]
    expense.original_amount_minor = amount_info["original_amount_minor"]
    expense.exchange_rate = amount_info["exchange_rate"]
    # delete-orphan cascade removes the old splits when we replace the list
    expense.splits = [Split(user_id=uid, share_paise=share) for uid, share in shares.items()]
    db.commit()
    db.refresh(expense)
    return expense


@router.delete("/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_expense(
    group_id: int,
    expense_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    group = get_group_for_member(group_id, current_user, db)
    expense = get_expense_in_group(expense_id, group, db)
    require_can_modify(expense, group, current_user)

    db.delete(expense)  # its splits are deleted too (cascade)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
