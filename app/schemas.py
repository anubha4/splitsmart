from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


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
    # INR expenses: send amount_paise (Rs 500 = 50000).
    amount_paise: int | None = Field(default=None, gt=0, description="Total in paise (INR only)")
    # Foreign-currency expenses: send currency + amount (e.g. USD and 10.50).
    currency: str = Field(default="INR", pattern="^[A-Za-z]{3}$")
    amount: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2,
        description="Total in the given currency, e.g. 10.50 (foreign currency only)",
    )
    paid_by: int | None = None  # defaults to the logged-in user
    split_type: Literal["equal", "exact", "percentage"]
    # equal: optional (empty = all group members). exact/percentage: required.
    splits: list[SplitEntry] = []

    @model_validator(mode="after")
    def check_amount_fields(self):
        if self.currency.upper() == "INR":
            if self.amount_paise is None:
                raise ValueError("amount_paise is required for INR expenses")
            if self.amount is not None:
                raise ValueError("Use amount_paise (not amount) for INR expenses")
        else:
            if self.amount is None:
                raise ValueError("amount is required for foreign-currency expenses")
            if self.amount_paise is not None:
                raise ValueError("Use amount (not amount_paise) for foreign-currency expenses")
        return self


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
    currency: str
    original_amount_minor: int | None
    exchange_rate: Decimal | None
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


# ---------- Payments (settling up) ----------
class PaymentCreate(BaseModel):
    to_user_id: int
    amount_paise: int = Field(gt=0, description="Amount paid, in paise. Rs 500 = 50000")
    note: str | None = Field(default=None, max_length=255)


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    group_id: int
    from_user_id: int
    to_user_id: int
    amount_paise: int
    note: str | None
    created_at: datetime


# ---------- Group statistics ----------
class MemberStats(BaseModel):
    user_id: int
    name: str
    paid_paise: int   # money this person actually paid out
    share_paise: int  # this person's share of all expenses


class ExpenseBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    description: str
    amount_paise: int
    paid_by: int


class GroupStatsOut(BaseModel):
    total_spent_paise: int
    expense_count: int
    members: list[MemberStats]
    largest_expense: ExpenseBrief | None
