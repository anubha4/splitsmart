from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: EmailStr


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class MemberAdd(BaseModel):
    email: EmailStr


class GroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_by: int
    members: list[UserOut]


class GroupSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


# ---------- Expenses ----------

class SplitEntry(BaseModel):
    user_id: int
    amount_paise: int | None = Field(default=None, gt=0)  # used for "exact"
    percentage: Decimal | None = Field(default=None, gt=0, le=100)  # used for "percentage"


class ExpenseCreate(BaseModel):
    description: str = Field(min_length=1, max_length=255)
    amount_paise: int = Field(gt=0, description="Total in paise. Rs 500 = 50000")
    paid_by: int | None = None  # defaults to the logged-in user
    split_type: Literal["equal", "exact", "percentage"]
    # equal: optional (empty = all group members). exact/percentage: required.
    splits: list[SplitEntry] = []


class SplitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    share_paise: int


class ExpenseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    group_id: int
    paid_by: int
    description: str
    amount_paise: int
    split_type: str
    created_at: datetime
    splits: list[SplitOut]


# ---------- Balances & settlement ----------
class BalanceOut(BaseModel):
    user_id: int
    name: str
    balance_paise: int  # positive = gets money back, negative = owes money


class SettlementOut(BaseModel):
    from_user_id: int
    from_name: str
    to_user_id: int
    to_name: str
    amount_paise: int


# ---------- Currency conversion ----------
class ConversionOut(BaseModel):
    amount: Decimal
    from_currency: str
    to_currency: str
    rate: Decimal
    amount_paise: int
    source: str = "Exchange rates: Frankfurter (frankfurter.dev)"
