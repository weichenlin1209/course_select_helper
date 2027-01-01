"""SQLAlchemy ORM models.

Public, version-controlled data: rulesets / buckets / gates (seeded from ``seeds/``).
Personal, never-committed data: courses, gate_records, settings (live only in the
local PostgreSQL volume).
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Float,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONBType = JSON().with_variant(JSONB(), "postgresql")
CreditsType = Numeric(6, 2).with_variant(Float(), "sqlite")


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Ruleset(Base):
    __tablename__ = "rulesets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    applicable_year: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    total_min_credits: Mapped[Decimal] = mapped_column(CreditsType, nullable=False)
    extra_credit_flags: Mapped[dict[str, Any]] = mapped_column(JSONBType, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now, onupdate=_now)

    buckets: Mapped[list["BucketRow"]] = relationship(
        back_populates="ruleset", cascade="all, delete-orphan", order_by="BucketRow.priority"
    )
    gates: Mapped[list["GateRow"]] = relationship(back_populates="ruleset", cascade="all, delete-orphan")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "applicable_year": self.applicable_year,
            "name": self.name,
            "total_min_credits": float(self.total_min_credits),
            "extra_credit_flags": dict(self.extra_credit_flags or {}),
            "is_active": self.is_active,
            "source_file": self.source_file,
            "content_hash": self.content_hash,
            "buckets": [b.to_dict() for b in self.buckets],
            "gates": [g.to_dict() for g in self.gates],
        }


class BucketRow(Base):
    __tablename__ = "buckets"
    __table_args__ = (UniqueConstraint("ruleset_id", "bucket_id", name="uq_bucket_ruleset_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ruleset_id: Mapped[int] = mapped_column(ForeignKey("rulesets.id", ondelete="CASCADE"), nullable=False)
    bucket_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    parent_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    min_credits: Mapped[Decimal | None] = mapped_column(CreditsType, nullable=True)
    max_credits: Mapped[Decimal | None] = mapped_column(CreditsType, nullable=True)
    min_courses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_courses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    filter: Mapped[list[Any]] = mapped_column(JSONBType, nullable=False, default=list)
    counts_toward_total: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    overflow_target: Mapped[str | None] = mapped_column(String(64), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="pool")
    allocation_scope: Mapped[dict[str, Any]] = mapped_column(JSONBType, nullable=False, default=dict)

    ruleset: Mapped[Ruleset] = relationship(back_populates="buckets")

    def to_dict(self) -> dict[str, Any]:
        return {
            "bucket_id": self.bucket_id,
            "name": self.name,
            "parent_id": self.parent_id,
            "kind": self.kind,
            "min_credits": None if self.min_credits is None else float(self.min_credits),
            "max_credits": None if self.max_credits is None else float(self.max_credits),
            "min_courses": self.min_courses,
            "max_courses": self.max_courses,
            "filter": list(self.filter or []),
            "counts_toward_total": self.counts_toward_total,
            "overflow_target": self.overflow_target,
            "priority": self.priority,
            "allocation_scope": dict(self.allocation_scope or {}),
        }


class GateRow(Base):
    __tablename__ = "gates"
    __table_args__ = (UniqueConstraint("ruleset_id", "gate_id", name="uq_gate_ruleset_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ruleset_id: Mapped[int] = mapped_column(ForeignKey("rulesets.id", ondelete="CASCADE"), nullable=False)
    gate_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    course_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    course_names: Mapped[list[Any]] = mapped_column(JSONBType, nullable=False, default=list)

    ruleset: Mapped[Ruleset] = relationship(back_populates="gates")

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "name": self.name,
            "course_code": self.course_code,
            "course_names": list(self.course_names or []),
        }


class GateRecord(Base):
    """Personal Boolean-gate state (e.g. English proficiency), keyed by stable gate_id."""

    __tablename__ = "gate_records"

    gate_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now, onupdate=_now)


class CourseRow(Base):
    """Personal course record. course_code is intentionally NOT unique: retakes are kept."""

    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    course_code: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    credits: Mapped[Decimal] = mapped_column(CreditsType, nullable=False, default=0)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    tags: Mapped[list[Any]] = mapped_column(JSONBType, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="NO_STATUS", index=True)
    semester: Mapped[str | None] = mapped_column(String(16), nullable=True)
    prerequisites: Mapped[list[Any]] = mapped_column(JSONBType, nullable=False, default=list)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    timetable_info: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)
    timetable_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now, onupdate=_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "course_code": self.course_code,
            "name": self.name,
            "credits": float(self.credits),
            "category": self.category,
            "tags": list(self.tags or []),
            "status": self.status,
            "semester": self.semester,
            "prerequisites": list(self.prerequisites or []),
            "notes": self.notes,
            "timetable_info": dict(self.timetable_info) if self.timetable_info else None,
            "timetable_synced_at": self.timetable_synced_at.isoformat() if self.timetable_synced_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ScheduleEntry(Base):
    """Personal timetable placement for one course in one academic semester."""

    __tablename__ = "schedule_entries"
    __table_args__ = (UniqueConstraint("semester", "course_id", name="uq_schedule_semester_course"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    semester: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), nullable=False)
    slots: Mapped[list[Any]] = mapped_column(JSONBType, nullable=False, default=list)
    classroom: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="scraped")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now, onupdate=_now)

    course: Mapped[CourseRow] = relationship()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "semester": self.semester,
            "course_id": self.course_id,
            "slots": list(self.slots or []),
            "classroom": self.classroom,
            "source": self.source,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class SettingRow(Base):
    """Personal key/value settings (active extra-credit flags, default include statuses...)."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONBType, nullable=False)
