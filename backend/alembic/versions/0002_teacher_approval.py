"""teacher approval: contact fields + approved_at on users (D-012, S-012)

Adds four nullable columns to users (full_name, school_name, mobile, approved_at)
and the CHECK ck_users_mobile_format (+91XXXXXXXXXX). Every teacher that exists
when this runs is marked approved, so nobody is locked out.

Written by hand (no enum change). Downgrade drops the CHECK and the columns:
approval state and teacher contact data are lost. Never downgrade in production.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-07

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('full_name', sa.String(length=100), nullable=True))
    op.add_column('users', sa.Column('school_name', sa.String(length=150), nullable=True))
    op.add_column('users', sa.Column('mobile', sa.String(length=13), nullable=True))
    op.add_column('users', sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        'ck_users_mobile_format', 'users',
        r"mobile IS NULL OR mobile ~ '^\+91[6-9][0-9]{9}$'",
    )
    # Existing teachers count as approved (S-012 UC 1 rule 4).
    op.execute("UPDATE users SET approved_at = now() WHERE role = 'teacher'")


def downgrade() -> None:
    op.drop_constraint('ck_users_mobile_format', 'users', type_='check')
    op.drop_column('users', 'approved_at')
    op.drop_column('users', 'mobile')
    op.drop_column('users', 'school_name')
    op.drop_column('users', 'full_name')
