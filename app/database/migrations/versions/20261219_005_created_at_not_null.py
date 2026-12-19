"""make audit timestamps non-null

Revision ID: 20261219_005
Revises: 20261219_004
Create Date: 2026-12-19

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261219_005"
down_revision: Union[str, Sequence[str], None] = "20261219_004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table_name in ("users", "assessments", "audio_records", "feedback"):
        op.execute(
            sa.text(
                f"UPDATE {table_name} SET created_at = COALESCE(created_at, now()) "
                "WHERE created_at IS NULL"
            )
        )
    op.execute(
        sa.text(
            "UPDATE users SET updated_at = COALESCE(updated_at, created_at, now()) "
            "WHERE updated_at IS NULL"
        )
    )

    op.alter_column(
        "users",
        "created_at",
        existing_type=sa.DateTime(timezone=True),
        existing_server_default=sa.text("now()"),
        nullable=False,
    )
    op.alter_column(
        "users",
        "updated_at",
        existing_type=sa.DateTime(timezone=True),
        existing_server_default=sa.text("now()"),
        nullable=False,
    )
    for table_name in ("assessments", "audio_records", "feedback"):
        op.alter_column(
            table_name,
            "created_at",
            existing_type=sa.DateTime(timezone=True),
            existing_server_default=sa.text("now()"),
            nullable=False,
        )


def downgrade() -> None:
    for table_name in ("assessments", "audio_records", "feedback"):
        op.alter_column(
            table_name,
            "created_at",
            existing_type=sa.DateTime(timezone=True),
            existing_server_default=sa.text("now()"),
            nullable=True,
        )
    op.alter_column(
        "users",
        "updated_at",
        existing_type=sa.DateTime(timezone=True),
        existing_server_default=sa.text("now()"),
        nullable=True,
    )
    op.alter_column(
        "users",
        "created_at",
        existing_type=sa.DateTime(timezone=True),
        existing_server_default=sa.text("now()"),
        nullable=True,
    )
