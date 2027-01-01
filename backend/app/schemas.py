"""Pydantic request / response schemas for the REST API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from .audit.types import Category, Status

CategoryLiteral = Literal["REQUIRED", "CORE_ELECTIVE", "ELECTIVE", "EXTERNAL", "GEN_ED", "PE"]
StatusLiteral = Literal["PASSED", "IN_PROGRESS", "PLANNED", "FAILED", "WAIVED", "NO_STATUS"]
BucketKindLiteral = Literal["pool", "constraint"]


# ---------------------------------------------------------------- courses
class CourseBase(BaseModel):
    course_code: str = Field(default="", max_length=64)
    name: str = Field(min_length=1, max_length=255)
    credits: float = Field(default=0, ge=0, le=100)
    category: CategoryLiteral = "ELECTIVE"
    tags: list[str] = Field(default_factory=list)
    status: StatusLiteral = "NO_STATUS"
    semester: str | None = Field(default=None, max_length=16)
    prerequisites: list[str] = Field(default_factory=list)
    notes: str | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be blank")
        return v.strip()


class CourseCreate(CourseBase):
    pass


class CourseUpdate(CourseBase):
    pass


class CourseOut(CourseBase):
    id: int
    timetable_info: dict[str, Any] | None = None
    timetable_synced_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------- timetable / schedule
class TimetableSyncIn(BaseModel):
    year: str = Field(min_length=4, max_length=8)
    course_ids: list[int] | None = None


class ScheduleSlotIn(BaseModel):
    day: int = Field(ge=1, le=7)
    periods: list[str] = Field(min_length=1)

    @field_validator("periods")
    @classmethod
    def _valid_periods(cls, v: list[str]) -> list[str]:
        valid = {str(i) for i in range(1, 10)} | {"A", "B", "C", "D"}
        cleaned = [str(p).strip().upper() for p in v if str(p).strip()]
        if not cleaned or any(p not in valid for p in cleaned):
            raise ValueError("節次須為 1-9 或 A-D")
        return list(dict.fromkeys(cleaned))


class PlacementIn(BaseModel):
    year: str = Field(min_length=4, max_length=8)
    course_id: int
    slots: list[ScheduleSlotIn] | None = None
    source: Literal["scraped", "manual"] = "scraped"


class PlacementOut(BaseModel):
    id: int
    semester: str
    course_id: int
    slots: list[dict[str, Any]]
    classroom: str | None = None
    source: str
    course_status: str | None = None


class TimetableCandidateOut(BaseModel):
    course: CourseOut
    placement: PlacementOut | None = None


class ConflictOut(BaseModel):
    day: int
    period: str
    course_ids: list[int]
    course_names: list[str]


class TimetableOut(BaseModel):
    year: str
    candidates: list[TimetableCandidateOut]
    placements: list[PlacementOut]
    conflicts: list[ConflictOut]


# ---------------------------------------------------------------- rules
class BucketIn(BaseModel):
    bucket_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    parent_id: str | None = None
    kind: BucketKindLiteral = "pool"
    min_credits: float | None = Field(default=None, ge=0)
    max_credits: float | None = Field(default=None, ge=0)
    min_courses: int | None = Field(default=None, ge=0)
    max_courses: int | None = Field(default=None, ge=0)
    filter: list[dict[str, Any]] = Field(default_factory=list)
    counts_toward_total: bool = True
    overflow_target: str | None = None
    priority: int = 100
    allocation_scope: dict[str, Any] = Field(default_factory=dict)


class GateIn(BaseModel):
    gate_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    course_code: str | None = None
    course_names: list[str] = Field(default_factory=list)


class RuleSetIn(BaseModel):
    schema_version: int = 1
    applicable_year: str = Field(default="", max_length=16)
    name: str = Field(min_length=1)
    total_min_credits: float = Field(ge=0)
    extra_credit_flags: dict[str, float] = Field(default_factory=dict)
    buckets: list[BucketIn]
    gates: list[GateIn] = Field(default_factory=list)


class RuleSetSummaryOut(BaseModel):
    id: int
    schema_version: int
    applicable_year: str
    name: str
    total_min_credits: float
    extra_credit_flags: dict[str, float]
    is_active: bool
    source_file: str | None
    content_hash: str | None
    bucket_count: int
    gate_count: int


class RuleSetOut(RuleSetSummaryOut):
    buckets: list[dict[str, Any]]
    gates: list[dict[str, Any]]


class GateStateOut(BaseModel):
    gate_id: str
    name: str
    course_code: str | None
    course_names: list[str]
    passed: bool


class GatePatch(BaseModel):
    passed: bool


# ---------------------------------------------------------------- audit
class AllocationOut(BaseModel):
    bucket_id: str
    bucket_name: str
    credits: float
    kind: str


class CourseAuditOut(BaseModel):
    id: int | None
    course_code: str
    name: str
    credits: float
    category: str
    tags: list[str]
    status: str
    semester: str | None
    prerequisites: list[str]
    allocations: list[AllocationOut]
    counted_credits: float
    wasted_credits: float
    voided: bool
    split: bool
    allocation_log: str
    warnings: list[str]


class AllocatedCourseOut(BaseModel):
    course_id: int | None
    name: str
    credits: float


class BucketResultOut(BaseModel):
    bucket_id: str
    name: str
    parent_id: str | None
    kind: str
    priority: int
    min_credits: float | None
    max_credits: float | None
    min_courses: int | None
    max_courses: int | None
    counts_toward_total: bool
    overflow_target: str | None
    allocated_credits: float
    direct_credits: float
    deficit_credits: float
    allocated_courses: list[AllocatedCourseOut]
    allocated_courses_count: int
    deficit_courses_count: int
    deficit_courses: list[str]
    passed: bool
    matched: int
    kept: list[str]
    voided: list[str]


class GateResultOut(BaseModel):
    gate_id: str
    name: str
    course_code: str | None
    course_names: list[str]
    passed: bool
    satisfied_by: str | None


class AuditOut(BaseModel):
    ruleset_id: int | None
    ruleset_name: str
    include_statuses: list[str]
    active_flags: list[str]
    effective_total_min_credits: float
    total_valid_credits: float
    total_deficit_credits: float
    free_credit_hint: float | None
    passed: bool
    buckets: list[BucketResultOut]
    gates: list[GateResultOut]
    courses: list[CourseAuditOut]


class CandidateIn(BaseModel):
    course_code: str = Field(default="", max_length=64)
    name: str = Field(min_length=1, max_length=255)
    credits: float = Field(default=0, ge=0, le=100)
    category: CategoryLiteral = "ELECTIVE"
    tags: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)


class SimulateIn(BaseModel):
    candidates: list[CandidateIn] = Field(min_length=1)
    include_statuses: list[StatusLiteral] | None = None


class FillOut(BaseModel):
    bucket_id: str
    name: str
    deficit_before: float
    deficit_after: float
    deficit_courses_before: list[str]
    deficit_courses_after: list[str]


class CandidateAnalysisOut(BaseModel):
    candidate: dict[str, Any]
    label: str
    leverage: float | None
    counted_credits: float
    wasted_credits: float
    fills_buckets: list[FillOut]
    total_before: float
    total_after: float
    total_delta: float
    reduces_total_deficit: bool
    warnings: list[str]
    allocation_log: str
    allocations: list[dict[str, Any]]
    note: str | None


class SimulateOut(BaseModel):
    base: AuditOut
    combined: AuditOut
    analyses: list[CandidateAnalysisOut]
    free_credit_hint_after: float | None


# ---------------------------------------------------------------- settings / backup
class SettingsOut(BaseModel):
    active_flags: list[str]


class SettingsPatch(BaseModel):
    active_flags: list[str] | None = None


class ImportResult(BaseModel):
    courses_created: int
    courses_updated: int
    gates_updated: int
    ruleset_created: bool
    ruleset_activated: bool


def parse_include_statuses(raw: str | None) -> list[Status]:
    if not raw:
        return [Status.PASSED, Status.WAIVED]
    out: list[Status] = []
    for token in raw.split(","):
        token = token.strip().upper()
        if token and Status(token) not in out:
            out.append(Status(token))
    return out or [Status.PASSED, Status.WAIVED]


__all__ = [
    "Category",
    "Status",
    "AllocationOut",
    "AllocatedCourseOut",
    "AuditOut",
    "BucketIn",
    "BucketResultOut",
    "CandidateAnalysisOut",
    "CandidateIn",
    "CourseAuditOut",
    "CourseBase",
    "CourseCreate",
    "CourseOut",
    "CourseUpdate",
    "FillOut",
    "GateIn",
    "GatePatch",
    "GateResultOut",
    "GateStateOut",
    "ImportResult",
    "RuleSetIn",
    "RuleSetOut",
    "RuleSetSummaryOut",
    "SettingsOut",
    "SettingsPatch",
    "SimulateIn",
    "SimulateOut",
    "ConflictOut",
    "PlacementIn",
    "PlacementOut",
    "ScheduleSlotIn",
    "TimetableCandidateOut",
    "TimetableOut",
    "TimetableSyncIn",
    "parse_include_statuses",
]
