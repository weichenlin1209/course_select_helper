"""Shared helpers for the audit / simulate endpoints."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..audit.types import Course, RuleSet, Status
from ..models import Ruleset
from ..seed import ACTIVE_FLAGS_KEY, active_ruleset, load_courses, load_gate_states, load_setting, ruleset_from_row


@dataclass
class AuditContext:
    ruleset: RuleSet
    courses: list[Course]
    gate_states: dict[str, bool]
    active_flags: list[str]


def _ruleset_stmt():
    return select(Ruleset).options(selectinload(Ruleset.buckets), selectinload(Ruleset.gates))


async def load_ruleset_row(session: AsyncSession, ruleset_id: int | None) -> Ruleset:
    if ruleset_id is None:
        return await active_ruleset(session)
    row = (await session.scalars(_ruleset_stmt().where(Ruleset.id == ruleset_id))).first()
    if row is None:
        raise HTTPException(status_code=404, detail="ruleset not found")
    return row


async def build_context(
    session: AsyncSession,
    ruleset_id: int | None = None,
) -> AuditContext:
    row = await load_ruleset_row(session, ruleset_id)
    flags = await load_setting(session, ACTIVE_FLAGS_KEY, [])
    return AuditContext(
        ruleset=ruleset_from_row(row),
        courses=await load_courses(session),
        gate_states=await load_gate_states(session),
        active_flags=[str(f) for f in (flags or [])],
    )


def normalize_include(include_statuses: Iterable[Status | str] | None) -> list[Status]:
    if not include_statuses:
        return [Status.PASSED, Status.WAIVED]
    return [Status(s) for s in include_statuses]
