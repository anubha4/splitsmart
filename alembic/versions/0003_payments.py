"""payments

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-21 09:32:45.334485

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the payments table, used to record people settling up."""
    op.create_table('payments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('group_id', sa.Integer(), nullable=False),
    sa.Column('from_user_id', sa.Integer(), nullable=False),
    sa.Column('to_user_id', sa.Integer(), nullable=False),
    sa.Column('amount_paise', sa.Integer(), nullable=False),
    sa.Column('note', sa.String(length=255), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['from_user_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['group_id'], ['groups.id'], ),
    sa.ForeignKeyConstraint(['to_user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_payments_from_user_id'), 'payments', ['from_user_id'], unique=False)
    op.create_index(op.f('ix_payments_group_id'), 'payments', ['group_id'], unique=False)
    op.create_index(op.f('ix_payments_to_user_id'), 'payments', ['to_user_id'], unique=False)


def downgrade() -> None:
    """Remove the payments table again."""
    op.drop_index(op.f('ix_payments_to_user_id'), table_name='payments')
    op.drop_index(op.f('ix_payments_group_id'), table_name='payments')
    op.drop_index(op.f('ix_payments_from_user_id'), table_name='payments')
    op.drop_table('payments')
