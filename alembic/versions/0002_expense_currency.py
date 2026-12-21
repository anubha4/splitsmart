"""expense currency

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-20 14:53:21.957306

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Remember the original currency, amount and exchange rate of an expense.

    Existing rows are all INR, so they get currency 'INR' from the server default.
    """
    op.add_column('expenses', sa.Column('currency', sa.String(length=3), server_default='INR', nullable=False))
    op.add_column('expenses', sa.Column('original_amount_minor', sa.Integer(), nullable=True))
    op.add_column('expenses', sa.Column('exchange_rate', sa.Numeric(precision=18, scale=8), nullable=True))


def downgrade() -> None:
    """Remove the currency columns again."""
    op.drop_column('expenses', 'exchange_rate')
    op.drop_column('expenses', 'original_amount_minor')
    op.drop_column('expenses', 'currency')
