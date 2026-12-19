"""add streak activity date

Revision ID: 20261219_004
Revises: 20261219_003
Create Date: 2026-12-19

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261219_004"
down_revision: Union[str, Sequence[str], None] = "20261219_003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("streak_last_date", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "streak_last_date")
