"""Side-effect-free graduation audit engine.

Pipeline (see ``Auditor.run``):
  1. Dedup by course_code / hard filter (blacklist + cap constraints), Boolean gates.
  2. Exact-match pass: lock named / coded courses into their buckets.
  3. Priority pass (narrow -> wide) with split allocation and overflow chaining.
  4. Gap analysis + per-course allocation log.

The module has no I/O and no framework imports; it is safe to call from pytest.
A future Max-Flow / ILP solver can replace ``Auditor`` as long as it returns an
``AuditResult``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Iterable, Sequence

from .types import (
    DEFAULT_INCLUDE_STATUSES,
    INF,
    PASSING_STATUSES,
    STATUS_RANK,
    ZERO,
    Bucket,
    Category,
    Course,
    Gate,
    RuleSet,
    Status,
    D,
    fmt_credits,
    normalize_name,
)

EXACT = "exact"
DIRECT = "direct"
OVERFLOW = "overflow"

LABEL_RECOMMENDED = "RECOMMENDED"
LABEL_FREE_ONLY = "FREE_ONLY"
LABEL_PARTIAL = "PARTIAL"
LABEL_WASTED = "WASTED"
LABEL_INFO = "INFO"


# ----------------------------------------------------------------------------
# Matching helpers
# ----------------------------------------------------------------------------
def condition_matches(course: Course, cond: dict[str, Any]) -> bool:
    """A condition is an AND of its fields; ``{"all": true}`` matches everything."""
    if cond.get("all"):
        return True
    cats = cond.get("category")
    if cats is not None:
        allowed = {c if isinstance(c, Category) else Category(c) for c in (cats if isinstance(cats, list) else [cats])}
        if course.category not in allowed:
            return False
    tags_any = cond.get("tags_any")
    if tags_any is not None and not (set(course.tags) & set(tags_any)):
        return False
    tags_all = cond.get("tags_all")
    if tags_all is not None and not set(tags_all) <= set(course.tags):
        return False
    codes = cond.get("course_codes")
    names = cond.get("names")
    if codes or names:
        code_ok = bool(codes) and course.course_code.strip() in {str(c).strip() for c in codes}
        name_ok = bool(names) and normalize_name(course.name) in {normalize_name(n) for n in names}
        if not (code_ok or name_ok):
            return False
    return True


def bucket_matches(course: Course, bucket: Bucket) -> bool:
    """Bucket filter = OR-list of conditions. Empty filter matches nothing."""
    return any(condition_matches(course, cond) for cond in bucket.filter)


def is_exact(bucket: Bucket) -> bool:
    return any("course_codes" in c or "names" in c for c in bucket.filter)


def is_catch_all(bucket: Bucket) -> bool:
    return any(c.get("all") for c in bucket.filter)


# ----------------------------------------------------------------------------
# Pure helpers
# ----------------------------------------------------------------------------
def dedupe(courses: Sequence[Course], include: Iterable[Status]) -> list[Course]:
    """Keep one record per course_code: the strongest status among ``include``.

    FAILED -> PASSED retakes therefore count exactly once; a course whose only
    record is FAILED (or otherwise excluded) is dropped entirely.
    """
    wanted = set(include)
    groups: dict[str, list[Course]] = {}
    for c in courses:
        groups.setdefault(c.dedup_key, []).append(c)
    out: list[Course] = []
    for group in groups.values():
        eligible = [c for c in group if c.status in wanted]
        if eligible:
            out.append(min(eligible, key=lambda c: STATUS_RANK[c.status]))
    return out


def check_prerequisites(course: Course, all_courses: Sequence[Course]) -> list[str]:
    """Return warnings for unmet prerequisites, judged against PASSED/WAIVED records.

    Status-agnostic on purpose: the caller decides whether a record is still
    hypothetical (IN_PROGRESS / PLANNED / what-if candidate) and worth checking.
    """
    passed_codes = set()
    passed_names = set()
    for c in all_courses:
        if c.status in PASSING_STATUSES:
            passed_codes.add(c.course_code.strip())
            passed_names.add(normalize_name(c.name))
    warnings: list[str] = []
    for p in course.prerequisites:
        p = str(p).strip()
        if not p:
            continue
        if p not in passed_codes and normalize_name(p) not in passed_names:
            warnings.append(f"先修課程未通過：{p}（擋修警告）")
    return warnings


# ----------------------------------------------------------------------------
# Result types
# ----------------------------------------------------------------------------
@dataclass
class Allocation:
    bucket_id: str
    credits: Decimal
    kind: str  # EXACT | DIRECT | OVERFLOW


@dataclass
class CourseAudit:
    course: Course
    allocations: list[Allocation] = field(default_factory=list)
    wasted_credits: Decimal = ZERO
    warnings: list[str] = field(default_factory=list)
    log_parts: list[str] = field(default_factory=list)
    home_bucket_id: str | None = None  # where a 0-credit course was placed

    @property
    def counted_credits(self) -> Decimal:
        return sum((a.credits for a in self.allocations), ZERO)

    @property
    def voided(self) -> bool:
        return self.course.credits > 0 and self.counted_credits == 0 and self.wasted_credits > 0

    @property
    def split(self) -> bool:
        """Credits ended up in more than one destination (or partly voided)."""
        return len(self.allocations) + (1 if self.wasted_credits > 0 else 0) > 1

    def to_dict(self, ruleset: RuleSet) -> dict[str, Any]:
        c = self.course
        return {
            "id": c.id,
            "course_code": c.course_code,
            "name": c.name,
            "credits": float(c.credits),
            "category": c.category.value,
            "tags": list(c.tags),
            "status": c.status.value,
            "semester": c.semester,
            "prerequisites": list(c.prerequisites),
            "allocations": [
                {
                    "bucket_id": a.bucket_id,
                    "bucket_name": ruleset.bucket(a.bucket_id).name,
                    "credits": float(a.credits),
                    "kind": a.kind,
                }
                for a in self.allocations
            ],
            "counted_credits": float(self.counted_credits),
            "wasted_credits": float(self.wasted_credits),
            "voided": self.voided,
            "split": self.split,
            "allocation_log": "，".join(self.log_parts),
            "warnings": list(self.warnings),
        }


@dataclass
class BucketResult:
    bucket: Bucket
    direct_credits: Decimal = ZERO
    allocated_credits: Decimal = ZERO
    deficit_credits: Decimal = ZERO
    allocated_courses: list[dict[str, Any]] = field(default_factory=list)
    allocated_courses_count: int = 0
    deficit_courses_count: int = 0
    deficit_courses: list[str] = field(default_factory=list)
    passed: bool = True
    # constraint-only statistics
    matched: int = 0
    kept: list[str] = field(default_factory=list)
    voided: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        b = self.bucket
        return {
            "bucket_id": b.bucket_id,
            "name": b.name,
            "parent_id": b.parent_id,
            "kind": b.kind,
            "priority": b.priority,
            "min_credits": None if b.min_credits is None else float(b.min_credits),
            "max_credits": None if b.max_credits is None else float(b.max_credits),
            "min_courses": b.min_courses,
            "max_courses": b.max_courses,
            "counts_toward_total": b.counts_toward_total,
            "overflow_target": b.overflow_target,
            "allocated_credits": float(self.allocated_credits),
            "direct_credits": float(self.direct_credits),
            "deficit_credits": float(self.deficit_credits),
            "allocated_courses": self.allocated_courses,
            "allocated_courses_count": self.allocated_courses_count,
            "deficit_courses_count": self.deficit_courses_count,
            "deficit_courses": list(self.deficit_courses),
            "passed": self.passed,
            "matched": self.matched,
            "kept": list(self.kept),
            "voided": list(self.voided),
        }


@dataclass
class GateResult:
    gate: Gate
    passed: bool
    satisfied_by: str | None  # "course" | "manual" | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate.gate_id,
            "name": self.gate.name,
            "course_code": self.gate.course_code,
            "course_names": list(self.gate.course_names),
            "passed": self.passed,
            "satisfied_by": self.satisfied_by,
        }


@dataclass
class AuditResult:
    ruleset: RuleSet
    include_statuses: list[Status]
    active_flags: list[str]
    effective_total_min_credits: Decimal
    total_valid_credits: Decimal
    total_deficit_credits: Decimal
    free_credit_hint: Decimal | None
    passed: bool
    buckets: list[BucketResult]
    gates: list[GateResult]
    courses: list[CourseAudit]

    def bucket_result(self, bucket_id: str) -> BucketResult | None:
        for r in self.buckets:
            if r.bucket.bucket_id == bucket_id:
                return r
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ruleset_id": self.ruleset.id,
            "ruleset_name": self.ruleset.name,
            "include_statuses": [s.value for s in self.include_statuses],
            "active_flags": list(self.active_flags),
            "effective_total_min_credits": float(self.effective_total_min_credits),
            "total_valid_credits": float(self.total_valid_credits),
            "total_deficit_credits": float(self.total_deficit_credits),
            "free_credit_hint": None if self.free_credit_hint is None else float(self.free_credit_hint),
            "passed": self.passed,
            "buckets": [b.to_dict() for b in self.buckets],
            "gates": [g.to_dict() for g in self.gates],
            "courses": [c.to_dict(self.ruleset) for c in self.courses],
        }


# ----------------------------------------------------------------------------
# Pipeline
# ----------------------------------------------------------------------------
class _Pipeline:
    def __init__(
        self,
        ruleset: RuleSet,
        raw_courses: Sequence[Course],
        include: Iterable[Status],
        gate_states: dict[str, bool] | None,
        active_flags: Iterable[str],
    ) -> None:
        self.rs = ruleset
        self.raw = list(raw_courses)
        self.include = set(include)
        self.gate_states = dict(gate_states or {})
        self.active_flags = list(active_flags or [])
        self.courses: list[Course] = []
        self.rem: list[Decimal] = []
        self.allocs: list[list[Allocation]] = []
        self.wasted: list[Decimal] = []
        self.voids: list[list[str]] = []
        self.warnings: list[list[str]] = []
        self.home: list[str | None] = []
        self.direct: dict[str, Decimal] = {b.bucket_id: ZERO for b in ruleset.buckets}
        self.members: dict[str, list[int]] = {b.bucket_id: [] for b in ruleset.buckets}
        self.stats: dict[str, dict[str, Any]] = {
            b.bucket_id: {"matched": 0, "kept": [], "voided": []} for b in ruleset.buckets if b.is_constraint
        }
        self.children: dict[str, list[Bucket]] = {b.bucket_id: ruleset.children(b.bucket_id) for b in ruleset.buckets}
        self.processed: set[str] = set()
        self.pending: list[tuple[int, Bucket, Decimal]] = []

    # -- ordering ---------------------------------------------------------
    def _ordered(self, buckets: Iterable[Bucket]) -> list[Bucket]:
        return sorted(buckets, key=lambda b: (b.priority, -self.rs.depth(b), b.bucket_id))

    # -- bookkeeping ------------------------------------------------------
    def _rolled(self, bucket_id: str) -> Decimal:
        """Direct credits plus everything rolled up from children."""
        total = self.direct[bucket_id]
        for child in self.children[bucket_id]:
            total += self._rolled(child.bucket_id)
        return total

    def _capacity(self, b: Bucket) -> Decimal:
        """Room left in ``b`` for *direct* allocation.

        Besides what has already rolled up from children, we reserve the
        unmet minimum of every child whose own pass has not run yet, so an
        early overflow from one sibling cannot starve a narrower sibling that
        is scheduled later (e.g. 人文 overflow must not crowd out 統合).
        """
        if b.max_credits is None:
            return INF
        used = self._rolled(b.bucket_id)
        for child in self.children[b.bucket_id]:
            if child.bucket_id not in self.processed and child.min_credits:
                used += max(ZERO, child.min_credits - self._rolled(child.bucket_id))
        remaining = b.max_credits - used
        return remaining if remaining > ZERO else ZERO

    def _can_admit(self, b: Bucket) -> bool:
        if self._capacity(b) <= ZERO:
            return False
        if b.max_courses is not None and len(self.members[b.bucket_id]) >= b.max_courses:
            return False
        return True

    def _admit(self, i: int, b: Bucket, credits: Decimal, kind: str) -> None:
        if i not in self.members[b.bucket_id]:
            self.members[b.bucket_id].append(i)
        if credits <= ZERO:
            return
        self.direct[b.bucket_id] += credits
        self.rem[i] -= credits
        self.allocs[i].append(Allocation(b.bucket_id, credits, kind))

    def _void(self, i: int, credits: Decimal, message: str) -> None:
        if credits <= ZERO:
            return
        self.rem[i] -= credits
        self.wasted[i] += credits
        self.voids[i].append(message)

    def _overflow(self, i: int, b: Bucket, credits: Decimal, seen: set[str] | None = None) -> None:
        target_id = b.overflow_target
        if target_id is None:
            self._void(i, credits, f"{fmt_credits(credits)} 學分不計入學分（{b.name}已額滿，overflow_target=NONE）")
            return
        if target_id not in self.processed:
            # Target still has pending sub-passes; its capacity is not final yet.
            self.pending.append((i, b, credits))
            return
        self._settle_overflow(i, b, credits, seen)

    def _settle_overflow(self, i: int, b: Bucket, credits: Decimal, seen: set[str] | None = None) -> None:
        target_id = b.overflow_target
        seen = seen or {b.bucket_id}
        if target_id in seen:
            self._void(i, credits, f"{fmt_credits(credits)} 學分不計入學分（溢位鏈形成循環）")
            return
        seen.add(target_id)
        target = self.rs.bucket(target_id)
        take = min(credits, self._capacity(target))
        if take > ZERO:
            self._admit(i, target, take, OVERFLOW)
        rest = credits - take
        if rest > ZERO:
            self._overflow(i, target, rest, seen)

    def _flush_pending(self, ready: str | None = None, final: bool = False) -> None:
        """Settle deferred overflows whose target has finished its own pass.

        ``ready`` names the bucket whose pass is about to run: its descendants
        are done by now, so its capacity is final and inflows can be settled
        *before* its own candidates are admitted.
        """
        progress = True
        while progress and self.pending:
            progress = False
            still_pending: list[tuple[int, Bucket, Decimal]] = []
            for i, b, credits in self.pending:
                if b.overflow_target in self.processed or b.overflow_target == ready:
                    progress = True
                    live = min(credits, self.rem[i])
                    if live > ZERO:
                        self._settle_overflow(i, b, live)
                else:
                    still_pending.append((i, b, credits))
            self.pending = still_pending
        if final and self.pending:
            raise RuntimeError("overflow could not be settled; check bucket priorities")

    # -- passes -----------------------------------------------------------
    def _prereq_warnings(self) -> None:
        for i, c in enumerate(self.courses):
            if c.status in (Status.IN_PROGRESS, Status.PLANNED):
                self.warnings[i] = check_prerequisites(c, self.raw)

    def _constraint_pass(self) -> None:
        for b in self._ordered(x for x in self.rs.buckets if x.is_constraint):
            st = self.stats[b.bucket_id]
            matched = [i for i, c in enumerate(self.courses) if self.rem[i] > ZERO and bucket_matches(c, b)]
            ordered = sorted(matched, key=lambda i: (STATUS_RANK[self.courses[i].status], i))
            kept: list[int] = []
            used = ZERO
            for i in ordered:
                credits = self.courses[i].credits
                if b.max_credits is not None and used + credits > b.max_credits:
                    break
                if b.max_courses is not None and len(kept) >= b.max_courses:
                    break
                kept.append(i)
                used += credits
            st["matched"] = len(matched)
            st["kept"] = [self.courses[i].name for i in kept]
            for i in ordered[len(kept):]:
                if b.max_credits is not None and b.max_credits <= ZERO:
                    reason = f"列入黑名單（{b.name}），修習亦不採計"
                elif b.max_courses is not None:
                    reason = f"已達{b.name} {b.max_courses} 門上限且 overflow_target=NONE，不計入學分"
                else:
                    reason = f"{b.name} 學分已達上限（{fmt_credits(b.max_credits)}）且 overflow_target=NONE，不計入學分"
                st["voided"].append(self.courses[i].name)
                self._void(i, self.rem[i], reason)

    def _exact_pass(self) -> None:
        for b in self._ordered(x for x in self.rs.buckets if not x.is_constraint and is_exact(x)):
            for i, c in enumerate(self.courses):
                if i in self.members[b.bucket_id]:
                    continue
                if self.rem[i] <= ZERO and c.credits > ZERO:
                    continue
                if not bucket_matches(c, b):
                    continue
                take = min(self.rem[i], self._capacity(b))
                self._admit(i, b, take, EXACT)
                if c.credits <= ZERO:
                    self.home[i] = b.bucket_id
                if self.rem[i] > ZERO:
                    self._overflow(i, b, self.rem[i])
            self.processed.add(b.bucket_id)

    def _priority_pass(self) -> None:
        for b in self._ordered(x for x in self.rs.buckets if not x.is_constraint):
            self._flush_pending(ready=b.bucket_id)
            for i, c in enumerate(self.courses):
                if self.rem[i] <= ZERO or i in self.members[b.bucket_id]:
                    continue
                if not bucket_matches(c, b):
                    continue
                if not self._can_admit(b):
                    self._overflow(i, b, self.rem[i])
                    continue
                take = min(self.rem[i], self._capacity(b))
                self._admit(i, b, take, DIRECT)
                if self.rem[i] > ZERO:
                    self._overflow(i, b, self.rem[i])
            self.processed.add(b.bucket_id)
        self._flush_pending(final=True)

    # -- collection -------------------------------------------------------
    def _credits_in(self, i: int, bucket_id: str) -> Decimal:
        return sum((a.credits for a in self.allocs[i] if a.bucket_id == bucket_id), ZERO)

    def _bucket_results(self) -> list[BucketResult]:
        results: list[BucketResult] = []
        for b in self.rs.buckets:
            members = self.members[b.bucket_id]
            names = {normalize_name(self.courses[i].name) for i in members}
            codes = {self.courses[i].course_code.strip() for i in members}
            if b.is_constraint:
                st = self.stats[b.bucket_id]
                results.append(
                    BucketResult(
                        bucket=b,
                        matched=st["matched"],
                        kept=list(st["kept"]),
                        voided=list(st["voided"]),
                    )
                )
                continue
            rolled = self._rolled(b.bucket_id)
            min_credits = b.min_credits or ZERO
            deficit = max(ZERO, min_credits - rolled)
            count = len(members)
            deficit_courses: list[str] = []
            for cond in b.filter:
                for code in cond.get("course_codes", []) or []:
                    if str(code).strip() not in codes:
                        deficit_courses.append(str(code))
                for name in cond.get("names", []) or []:
                    if normalize_name(name) not in names:
                        deficit_courses.append(str(name))
            deficit_courses_count = max(0, (b.min_courses or 0) - count)
            results.append(
                BucketResult(
                    bucket=b,
                    direct_credits=self.direct[b.bucket_id],
                    allocated_credits=rolled,
                    deficit_credits=deficit,
                    allocated_courses=[
                        {
                            "course_id": self.courses[i].id,
                            "name": self.courses[i].name,
                            "credits": float(self._credits_in(i, b.bucket_id)),
                        }
                        for i in members
                    ],
                    allocated_courses_count=count,
                    deficit_courses_count=deficit_courses_count,
                    deficit_courses=deficit_courses,
                    passed=deficit == ZERO and deficit_courses_count == 0,
                )
            )
        return results

    def _gate_results(self) -> list[GateResult]:
        out: list[GateResult] = []
        for g in self.rs.gates:
            passed_by_course = any(
                c.status in PASSING_STATUSES
                and (
                    (g.course_code and c.course_code.strip() == g.course_code.strip())
                    or normalize_name(c.name) in {normalize_name(n) for n in g.course_names}
                )
                for c in self.raw
            )
            manual = bool(self.gate_states.get(g.gate_id, False))
            out.append(
                GateResult(
                    gate=g,
                    passed=passed_by_course or manual,
                    satisfied_by="course" if passed_by_course else ("manual" if manual else None),
                )
            )
        return out

    def _course_audits(self) -> list[CourseAudit]:
        audits: list[CourseAudit] = []
        for i, c in enumerate(self.courses):
            parts: list[str] = []
            if c.credits <= ZERO:
                if self.home[i]:
                    parts.append(f"0 學分課程，歸入{self.rs.bucket(self.home[i]).name}（Boolean Gate 另行檢核）")
                elif self.voids[i]:
                    parts.extend(self.voids[i])
                else:
                    parts.append("0 學分課程，不計學分")
            else:
                for a in self.allocs[i]:
                    name = self.rs.bucket(a.bucket_id).name
                    if a.kind == OVERFLOW:
                        parts.append(f"{fmt_credits(a.credits)} 學分溢位至{name}")
                    elif a.kind == EXACT:
                        parts.append(f"{fmt_credits(a.credits)} 學分填入{name}（指定必修）")
                    else:
                        parts.append(f"{fmt_credits(a.credits)} 學分填入{name}")
                parts.extend(self.voids[i])
            audits.append(
                CourseAudit(
                    course=c,
                    allocations=list(self.allocs[i]),
                    wasted_credits=self.wasted[i],
                    warnings=list(self.warnings[i]),
                    log_parts=parts,
                    home_bucket_id=self.home[i],
                )
            )
        return audits

    def run(self) -> AuditResult:
        self.courses = dedupe(self.raw, self.include)
        n = len(self.courses)
        self.rem = [c.credits for c in self.courses]
        self.allocs = [[] for _ in range(n)]
        self.wasted = [ZERO] * n
        self.voids = [[] for _ in range(n)]
        self.warnings = [[] for _ in range(n)]
        self.home = [None] * n
        self.processed = set()
        self.pending = []

        self._prereq_warnings()
        self._constraint_pass()
        self._exact_pass()
        self._priority_pass()

        buckets = self._bucket_results()
        gates = self._gate_results()
        total_valid = sum(
            (r.direct_credits for r in buckets if r.bucket.counts_toward_total and not r.bucket.is_constraint),
            ZERO,
        )
        effective = self.rs.effective_total(self.active_flags)
        total_deficit = max(ZERO, effective - total_valid)
        pools = [r for r in buckets if not r.bucket.is_constraint]
        specific = [r for r in pools if not is_catch_all(r.bucket)]
        free_hint = total_deficit if total_deficit > ZERO and all(r.passed for r in specific) else None
        passed = (
            total_deficit == ZERO
            and all(r.passed for r in pools)
            and all(g.passed for g in gates)
        )
        return AuditResult(
            ruleset=self.rs,
            include_statuses=[s for s in Status if s in self.include],
            active_flags=list(self.active_flags),
            effective_total_min_credits=effective,
            total_valid_credits=total_valid,
            total_deficit_credits=total_deficit,
            free_credit_hint=free_hint,
            passed=passed,
            buckets=buckets,
            gates=gates,
            courses=self._course_audits(),
        )


class Auditor:
    """Stateless façade: one instance per RuleSet, safe to reuse across runs."""

    def __init__(self, ruleset: RuleSet) -> None:
        ruleset.validate()
        self.ruleset = ruleset

    def run(
        self,
        courses: Sequence[Course],
        include_statuses: Iterable[Status | str] | None = None,
        gate_states: dict[str, bool] | None = None,
        active_flags: Iterable[str] | None = None,
    ) -> AuditResult:
        include = (
            {Status(s) for s in include_statuses}
            if include_statuses
            else set(DEFAULT_INCLUDE_STATUSES)
        )
        return _Pipeline(self.ruleset, courses, include, gate_states, active_flags).run()


# ----------------------------------------------------------------------------
# What-If simulation
# ----------------------------------------------------------------------------
def analyze_candidate(
    auditor: Auditor,
    base: AuditResult,
    base_courses: Sequence[Course],
    candidate: Course,
    include_statuses: Iterable[Status | str] | None,
    gate_states: dict[str, bool] | None,
    active_flags: Iterable[str] | None,
) -> dict[str, Any]:
    """Score one hypothetical course against the current audit."""
    single = auditor.run(list(base_courses) + [candidate], include_statuses, gate_states, active_flags)
    audit = next((a for a in single.courses if a.course is candidate), None)

    fills = []
    for rb in single.buckets:
        bb = base.bucket_result(rb.bucket.bucket_id)
        if bb is None or rb.bucket.is_constraint:
            continue
        if rb.deficit_credits < bb.deficit_credits or rb.deficit_courses_count < bb.deficit_courses_count:
            fills.append(
                {
                    "bucket_id": rb.bucket.bucket_id,
                    "name": rb.bucket.name,
                    "deficit_before": float(bb.deficit_credits),
                    "deficit_after": float(rb.deficit_credits),
                    "deficit_courses_before": list(bb.deficit_courses),
                    "deficit_courses_after": list(rb.deficit_courses),
                }
            )

    warnings = check_prerequisites(candidate, list(base_courses))
    if audit is None:
        note = "與既有課程（同課號／同名）重複，未產生額外效益"
        counted = ZERO
        wasted = ZERO
        log = []
        allocations: list[dict[str, Any]] = []
    else:
        note = None
        counted = audit.counted_credits
        wasted = audit.wasted_credits
        log = audit.log_parts
        allocations = audit.to_dict(auditor.ruleset)["allocations"]

    credits = candidate.credits
    if credits <= ZERO:
        label = LABEL_INFO
    elif counted <= ZERO:
        label = LABEL_WASTED
    elif wasted > ZERO:
        label = LABEL_PARTIAL
    elif any(not is_catch_all(auditor.ruleset.bucket(f["bucket_id"])) for f in fills):
        label = LABEL_RECOMMENDED
    else:
        label = LABEL_FREE_ONLY

    return {
        "candidate": {
            "course_code": candidate.course_code,
            "name": candidate.name,
            "credits": float(credits),
            "category": candidate.category.value,
            "tags": list(candidate.tags),
            "status": candidate.status.value,
            "prerequisites": list(candidate.prerequisites),
        },
        "label": label,
        "leverage": float(counted / credits) if credits > ZERO else None,
        "counted_credits": float(counted),
        "wasted_credits": float(wasted),
        "fills_buckets": fills,
        "total_before": float(base.total_valid_credits),
        "total_after": float(single.total_valid_credits),
        "total_delta": float(single.total_valid_credits - base.total_valid_credits),
        "reduces_total_deficit": single.total_deficit_credits < base.total_deficit_credits,
        "warnings": warnings,
        "allocation_log": "，".join(log),
        "allocations": allocations,
        "note": note,
    }


def simulate(
    ruleset: RuleSet,
    base_courses: Sequence[Course],
    candidates: Sequence[Course],
    include_statuses: Iterable[Status | str] | None = None,
    gate_states: dict[str, bool] | None = None,
    active_flags: Iterable[str] | None = None,
) -> dict[str, Any]:
    auditor = Auditor(ruleset)
    base = auditor.run(base_courses, include_statuses, gate_states, active_flags)
    combined = auditor.run(list(base_courses) + list(candidates), include_statuses, gate_states, active_flags)
    analyses = [
        analyze_candidate(auditor, base, base_courses, c, include_statuses, gate_states, active_flags)
        for c in candidates
    ]
    return {
        "base": base.to_dict(),
        "combined": combined.to_dict(),
        "analyses": analyses,
        "free_credit_hint_after": None if combined.free_credit_hint is None else float(combined.free_credit_hint),
    }
