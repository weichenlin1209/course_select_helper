"""Pure data types for the audit engine.

No FastAPI / SQLAlchemy / I/O imports live in this package: every type here is a
plain dataclass so the engine can be exercised directly from pytest.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any, Iterable


class Status(str, Enum):
    PASSED = "PASSED"
    IN_PROGRESS = "IN_PROGRESS"
    PLANNED = "PLANNED"
    FAILED = "FAILED"
    WAIVED = "WAIVED"
    NO_STATUS = "NO_STATUS"


class Category(str, Enum):
    REQUIRED = "REQUIRED"
    CORE_ELECTIVE = "CORE_ELECTIVE"
    ELECTIVE = "ELECTIVE"
    EXTERNAL = "EXTERNAL"
    GEN_ED = "GEN_ED"
    PE = "PE"


# Lower rank == stronger evidence of completion; used for dedup and ordering.
STATUS_RANK: dict[Status, int] = {
    Status.PASSED: 0,
    Status.WAIVED: 1,
    Status.IN_PROGRESS: 2,
    Status.PLANNED: 3,
    Status.FAILED: 4,
    Status.NO_STATUS: 5,
}
PASSING_STATUSES = frozenset({Status.PASSED, Status.WAIVED})
# PASSED and WAIVED (免修／抵免) both count as satisfied by default.
DEFAULT_INCLUDE_STATUSES = (Status.PASSED, Status.WAIVED)

POOL = "pool"
CONSTRAINT = "constraint"
KINDS = (POOL, CONSTRAINT)

ZERO = Decimal("0")
INF = Decimal("Infinity")


def D(value: Any) -> Decimal:
    """Coerce ints / floats / strings / Decimal into an exact Decimal."""
    if isinstance(value, Decimal):
        return value
    if value is None:
        return ZERO
    if isinstance(value, bool):
        raise TypeError("credits must be numeric")
    return Decimal(str(value))


def fmt_credits(value: Any) -> str:
    """Render credits for human-readable logs: 3 -> '3', 1.5 -> '1.5'."""
    v = D(value).normalize()
    if v == v.to_integral_value():
        return str(int(v))
    return format(v, "f")


def normalize_name(text: Any) -> str:
    """Normalize course names so full/half-width punctuation and whitespace match."""
    s = str(text or "").strip()
    for src, dst in (("（", "("), ("）", ")"), ("：", ":"), ("，", ","), ("　", " ")):
        s = s.replace(src, dst)
    return "".join(s.split()).lower()


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(v) for v in value]


@dataclass
class Course:
    id: int | None = None
    course_code: str = ""
    name: str = ""
    credits: Decimal = ZERO
    category: Category = Category.ELECTIVE
    tags: list[str] = field(default_factory=list)
    status: Status = Status.PLANNED
    semester: str | None = None
    prerequisites: list[str] = field(default_factory=list)
    notes: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Course":
        return cls(
            id=data.get("id"),
            course_code=str(data.get("course_code") or ""),
            name=str(data.get("name") or ""),
            credits=D(data.get("credits", 0)),
            category=Category(data.get("category", Category.ELECTIVE.value)),
            tags=_as_list(data.get("tags")),
            status=Status(data.get("status", Status.PLANNED.value)),
            semester=data.get("semester"),
            prerequisites=_as_list(data.get("prerequisites")),
            notes=data.get("notes"),
        )

    @property
    def dedup_key(self) -> str:
        return self.course_code.strip() or normalize_name(self.name)


@dataclass
class Bucket:
    bucket_id: str
    name: str
    parent_id: str | None = None
    min_credits: Decimal | None = None
    max_credits: Decimal | None = None
    min_courses: int | None = None
    max_courses: int | None = None
    # OR-list of conditions; every condition is an AND of its fields.
    # An empty list matches nothing; {"all": true} matches everything.
    filter: list[dict[str, Any]] = field(default_factory=list)
    counts_toward_total: bool = True
    overflow_target: str | None = None
    priority: int = 100
    kind: str = POOL
    allocation_scope: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Bucket":
        kind = data.get("kind", POOL)
        if kind not in KINDS:
            raise ValueError(f"bucket {data.get('bucket_id')!r}: unknown kind {kind!r}")
        raw_filter = data.get("filter", [])
        if isinstance(raw_filter, dict):
            raw_filter = [raw_filter]
        return cls(
            bucket_id=str(data["bucket_id"]),
            name=str(data.get("name") or data["bucket_id"]),
            parent_id=data.get("parent_id") or None,
            min_credits=D(data["min_credits"]) if data.get("min_credits") is not None else None,
            max_credits=D(data["max_credits"]) if data.get("max_credits") is not None else None,
            min_courses=int(data["min_courses"]) if data.get("min_courses") is not None else None,
            max_courses=int(data["max_courses"]) if data.get("max_courses") is not None else None,
            filter=[dict(cond) for cond in raw_filter],
            counts_toward_total=bool(data.get("counts_toward_total", True)),
            overflow_target=data.get("overflow_target") or None,
            priority=int(data.get("priority", 100)),
            kind=kind,
            allocation_scope=dict(data.get("allocation_scope") or {}),
        )

    @property
    def is_constraint(self) -> bool:
        return self.kind == CONSTRAINT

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
            "filter": self.filter,
            "counts_toward_total": self.counts_toward_total,
            "overflow_target": self.overflow_target,
            "priority": self.priority,
            "allocation_scope": self.allocation_scope,
        }


@dataclass
class Gate:
    gate_id: str
    name: str
    course_code: str | None = None
    course_names: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Gate":
        return cls(
            gate_id=str(data["gate_id"]),
            name=str(data.get("name") or data["gate_id"]),
            course_code=data.get("course_code") or None,
            course_names=_as_list(data.get("course_names")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "name": self.name,
            "course_code": self.course_code,
            "course_names": list(self.course_names),
        }


@dataclass
class RuleSet:
    schema_version: int
    applicable_year: str
    name: str
    total_min_credits: Decimal
    extra_credit_flags: dict[str, Decimal]
    buckets: list[Bucket]
    gates: list[Gate]
    id: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any], ruleset_id: int | None = None) -> "RuleSet":
        buckets = [Bucket.from_dict(b) for b in data.get("buckets", [])]
        flags = {str(k): D(v) for k, v in (data.get("extra_credit_flags") or {}).items()}
        rs = cls(
            schema_version=int(data.get("schema_version", 1)),
            applicable_year=str(data.get("applicable_year") or ""),
            name=str(data.get("name") or ""),
            total_min_credits=D(data.get("total_min_credits", 0)),
            extra_credit_flags=flags,
            buckets=buckets,
            gates=[Gate.from_dict(g) for g in data.get("gates", [])],
            id=ruleset_id if ruleset_id is not None else data.get("id"),
        )
        rs.validate()
        return rs

    def validate(self) -> None:
        ids = [b.bucket_id for b in self.buckets]
        if len(ids) != len(set(ids)):
            dupes = sorted({i for i in ids if ids.count(i) > 1})
            raise ValueError(f"duplicate bucket_id: {dupes}")
        known = set(ids)
        for b in self.buckets:
            if b.parent_id and b.parent_id not in known:
                raise ValueError(f"bucket {b.bucket_id!r}: unknown parent_id {b.parent_id!r}")
            if b.overflow_target and b.overflow_target not in known:
                raise ValueError(f"bucket {b.bucket_id!r}: unknown overflow_target {b.overflow_target!r}")
        # parent chain must terminate
        for b in self.buckets:
            seen = {b.bucket_id}
            cur = b
            while cur.parent_id:
                if cur.parent_id in seen:
                    raise ValueError(f"bucket {b.bucket_id!r}: parent cycle")
                seen.add(cur.parent_id)
                cur = self.bucket(cur.parent_id)
        # overflow chain must terminate and may never point into a constraint node
        constraint_ids = {b.bucket_id for b in self.buckets if b.is_constraint}
        for b in self.buckets:
            if b.overflow_target in constraint_ids:
                raise ValueError(f"bucket {b.bucket_id!r}: overflow_target must be a pool, not a constraint")
            seen = {b.bucket_id}
            cur = b
            while cur.overflow_target:
                if cur.overflow_target in seen:
                    raise ValueError(f"bucket {b.bucket_id!r}: overflow cycle")
                seen.add(cur.overflow_target)
                cur = self.bucket(cur.overflow_target)
        gate_ids = [g.gate_id for g in self.gates]
        if len(gate_ids) != len(set(gate_ids)):
            raise ValueError("duplicate gate_id")

    def bucket(self, bucket_id: str) -> Bucket:
        for b in self.buckets:
            if b.bucket_id == bucket_id:
                return b
        raise KeyError(bucket_id)

    def children(self, bucket_id: str) -> list[Bucket]:
        return [b for b in self.buckets if b.parent_id == bucket_id]

    def depth(self, bucket: Bucket) -> int:
        d = 0
        cur = bucket
        while cur.parent_id:
            d += 1
            cur = self.bucket(cur.parent_id)
        return d

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "applicable_year": self.applicable_year,
            "name": self.name,
            "total_min_credits": float(self.total_min_credits),
            "extra_credit_flags": {k: float(v) for k, v in self.extra_credit_flags.items()},
            "buckets": [b.to_dict() for b in self.buckets],
            "gates": [g.to_dict() for g in self.gates],
        }

    def effective_total(self, active_flags: Iterable[str] = ()) -> Decimal:
        total = D(self.total_min_credits)
        for flag in active_flags:
            if flag in self.extra_credit_flags:
                total += self.extra_credit_flags[flag]
        return total
