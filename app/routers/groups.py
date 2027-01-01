from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Group, GroupMember, Payment, User
from app.schemas import GroupCreate, GroupOut, GroupSummary, MemberAdd

router = APIRouter(prefix="/groups", tags=["groups"])


def get_group_for_member(group_id: int, user: User, db: Session) -> Group:
    """Return the group only if it exists AND the user is a member of it."""
    group = db.get(Group, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Group not found")

    is_member = db.scalar(
        select(GroupMember.id).where(
            GroupMember.group_id == group_id, GroupMember.user_id == user.id
        )
    )
    if is_member is None:
        raise HTTPException(status_code=403, detail="You are not a member of this group")
    return group


def serialize_group(group: Group) -> GroupOut:
    return GroupOut(
        id=group.id,
        name=group.name,
        created_by=group.created_by,
        members=[m.user for m in group.members],
    )


@router.post("", response_model=GroupOut, status_code=status.HTTP_201_CREATED)
def create_group(
    data: GroupCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    group = Group(name=data.name, created_by=current_user.id)
    group.members.append(GroupMember(user_id=current_user.id))  # creator joins automatically
    db.add(group)
    db.commit()
    db.refresh(group)
    return serialize_group(group)


@router.get("", response_model=list[GroupSummary])
def list_my_groups(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    stmt = (
        select(Group)
        .join(GroupMember, GroupMember.group_id == Group.id)
        .where(GroupMember.user_id == current_user.id)
        .order_by(Group.id)
    )
    return db.scalars(stmt).all()


@router.get("/{group_id}", response_model=GroupOut)
def get_group(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    group = get_group_for_member(group_id, current_user, db)
    return serialize_group(group)


@router.post("/{group_id}/members", response_model=GroupOut, status_code=status.HTTP_201_CREATED)
def add_member(
    group_id: int,
    data: MemberAdd,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    group = get_group_for_member(group_id, current_user, db)

    new_user = db.scalar(select(User).where(User.email == data.email.lower()))
    if new_user is None:
        raise HTTPException(status_code=404, detail="No user with that email")

    already = db.scalar(
        select(GroupMember.id).where(
            GroupMember.group_id == group_id, GroupMember.user_id == new_user.id
        )
    )
    if already is not None:
        raise HTTPException(status_code=400, detail="User is already a member")

    group.members.append(GroupMember(user_id=new_user.id))
    db.commit()
    db.refresh(group)
    return serialize_group(group)


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_group(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a group and everything in it. Only the person who created it may do this."""
    group = get_group_for_member(group_id, current_user, db)
    if group.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="Only the group creator can delete the group")

    # Members, expenses and splits are removed by the ORM cascade. Payments have no such
    # relationship on Group, so they are removed first (otherwise the foreign key would block it).
    db.execute(delete(Payment).where(Payment.group_id == group_id))
    db.delete(group)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
