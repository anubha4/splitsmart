from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Group, Payment, User
from app.routers.balances import load_group_balances
from app.routers.groups import get_group_for_member
from app.schemas import PaymentCreate, PaymentOut

router = APIRouter(prefix="/groups/{group_id}/payments", tags=["payments"])


@router.post("", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def record_payment(
    group_id: int,
    data: PaymentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """The logged-in user records that they paid `to_user_id` some money."""
    get_group_for_member(group_id, current_user, db)
    balances, _ = load_group_balances(group_id, db)

    if data.to_user_id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot pay yourself")
    if data.to_user_id not in balances:
        raise HTTPException(status_code=400, detail="The receiver is not a member of this group")

    # Stop nonsense payments: only debtors pay, only creditors receive, never more than owed.
    owes = -balances[current_user.id]
    if owes <= 0:
        raise HTTPException(status_code=400, detail="You do not owe anything in this group")
    if data.amount_paise > owes:
        raise HTTPException(status_code=400, detail=f"You only owe {owes} paise in this group")
    is_owed = balances[data.to_user_id]
    if is_owed <= 0:
        raise HTTPException(status_code=400, detail="That member is not owed anything")
    if data.amount_paise > is_owed:
        raise HTTPException(status_code=400, detail=f"That member is only owed {is_owed} paise")

    payment = Payment(
        group_id=group_id,
        from_user_id=current_user.id,
        to_user_id=data.to_user_id,
        amount_paise=data.amount_paise,
        note=data.note,
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return payment


@router.get("", response_model=list[PaymentOut])
def list_payments(
    group_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_group_for_member(group_id, current_user, db)
    stmt = (
        select(Payment)
        .where(Payment.group_id == group_id)
        .order_by(Payment.created_at.desc(), Payment.id.desc())
        .offset(skip)
        .limit(limit)
    )
    return db.scalars(stmt).all()


@router.delete("/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_payment(
    group_id: int,
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Undo a payment recorded by mistake (the payer or the group creator)."""
    group: Group = get_group_for_member(group_id, current_user, db)
    payment = db.get(Payment, payment_id)
    if payment is None or payment.group_id != group_id:
        raise HTTPException(status_code=404, detail="Payment not found")
    if current_user.id not in (payment.from_user_id, group.created_by):
        raise HTTPException(
            status_code=403, detail="Only the payer or the group creator can undo a payment"
        )
    db.delete(payment)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
