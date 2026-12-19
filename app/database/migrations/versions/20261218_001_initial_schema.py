"""initial database schema

Revision ID: 20261218_001
Revises:
Create Date: 2026-12-18

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261218_001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.String(255)),
        sa.Column("first_name", sa.String(255)),
        sa.Column("latest_cefr_level", sa.String(2)),
        sa.Column("latest_ielts_band", sa.Float()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_users_telegram_id", "users", ["telegram_id"], unique=True)

    op.create_table(
        "assessments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("assessment_type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("overall_band", sa.Float()),
        sa.Column("cefr_level", sa.String(2)),
        sa.Column("confidence", sa.String(16)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_assessments_user_id", "assessments", ["user_id"])

    op.create_table(
        "assessment_scores",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("assessment_id", sa.Integer(), sa.ForeignKey("assessments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fluency_score", sa.Float()),
        sa.Column("lexical_score", sa.Float()),
        sa.Column("grammar_score", sa.Float()),
        sa.Column("pronunciation_score", sa.Float()),
    )
    op.create_index("ix_assessment_scores_assessment_id", "assessment_scores", ["assessment_id"], unique=True)

    op.create_table(
        "audio_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("assessment_id", sa.Integer(), sa.ForeignKey("assessments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_reference", sa.String(1024)),
        sa.Column("duration", sa.Float()),
        sa.Column("format", sa.String(16)),
        sa.Column("transcription", sa.Text()),
        sa.Column("retention_status", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_audio_records_assessment_id", "audio_records", ["assessment_id"])

    op.create_table(
        "feedback",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("assessment_id", sa.Integer(), sa.ForeignKey("assessments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("strengths", sa.Text()),
        sa.Column("weaknesses", sa.Text()),
        sa.Column("grammar_corrections", sa.Text()),
        sa.Column("vocabulary_suggestions", sa.Text()),
        sa.Column("pronunciation_feedback", sa.Text()),
        sa.Column("recommendations", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_feedback_assessment_id", "feedback", ["assessment_id"], unique=True)


def downgrade() -> None:
    op.drop_table("feedback")
    op.drop_table("audio_records")
    op.drop_table("assessment_scores")
    op.drop_table("assessments")
    op.drop_table("users")
