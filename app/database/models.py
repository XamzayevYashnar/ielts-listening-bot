from datetime import date, datetime
from typing import Optional

from sqlalchemy import BigInteger, Date, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[Optional[str]] = mapped_column(String(255))
    first_name: Mapped[Optional[str]] = mapped_column(String(255))
    latest_cefr_level: Mapped[Optional[str]] = mapped_column(String(2))
    latest_ielts_band: Mapped[Optional[float]] = mapped_column(Float)
    streak_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    streak_last_date: Mapped[Optional[date]] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    assessments: Mapped[list["Assessment"]] = relationship(back_populates="user")


class Assessment(Base):
    __tablename__ = "assessments"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    assessment_type: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="completed")
    overall_band: Mapped[Optional[float]] = mapped_column(Float)
    cefr_level: Mapped[Optional[str]] = mapped_column(String(2))
    confidence: Mapped[Optional[str]] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship(back_populates="assessments")
    scores: Mapped[Optional["AssessmentScore"]] = relationship(
        back_populates="assessment", cascade="all, delete-orphan", uselist=False
    )


class AssessmentScore(Base):
    __tablename__ = "assessment_scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), unique=True, index=True
    )
    fluency_score: Mapped[Optional[float]] = mapped_column(Float)
    lexical_score: Mapped[Optional[float]] = mapped_column(Float)
    grammar_score: Mapped[Optional[float]] = mapped_column(Float)
    pronunciation_score: Mapped[Optional[float]] = mapped_column(Float)

    assessment: Mapped["Assessment"] = relationship(back_populates="scores")


class AudioRecord(Base):
    __tablename__ = "audio_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True
    )
    file_reference: Mapped[Optional[str]] = mapped_column(String(1024))
    duration: Mapped[Optional[float]] = mapped_column(Float)
    format: Mapped[Optional[str]] = mapped_column(String(16))
    transcription: Mapped[Optional[str]] = mapped_column(Text)
    retention_status: Mapped[str] = mapped_column(String(32), default="temporary")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), unique=True, index=True
    )
    strengths: Mapped[Optional[str]] = mapped_column(Text)
    weaknesses: Mapped[Optional[str]] = mapped_column(Text)
    grammar_corrections: Mapped[Optional[str]] = mapped_column(Text)
    vocabulary_suggestions: Mapped[Optional[str]] = mapped_column(Text)
    pronunciation_feedback: Mapped[Optional[str]] = mapped_column(Text)
    recommendations: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
