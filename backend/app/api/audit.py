"""Audit pipeline + what-if simulation endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit.engine import Auditor, simulate
from ..audit.types import Course, Status
from ..db import get_session
from ..schemas import AuditOut, SimulateIn, SimulateOut, parse_include_statuses
from .deps import build_context, normalize_include

router = APIRouter(prefix="/api", tags=["audit"])


@router.get("/audit", response_model=AuditOut)
async def audit(
    include_statuses: str | None = Query(default=None, description="Comma list, e.g. PASSED,IN_PROGRESS"),
    ruleset_id: int | None = None,
    session: AsyncSession = Depends(get_session),
) -> dict:
    ctx = await build_context(session, ruleset_id)
    include = parse_include_statuses(include_statuses)
    result = Auditor(ctx.ruleset).run(ctx.courses, include_statuses=include, gate_states=ctx.gate_states, active_flags=ctx.active_flags)
    return result.to_dict()


@router.post("/simulate", response_model=SimulateOut)
async def what_if(payload: SimulateIn, ruleset_id: int | None = None, session: AsyncSession = Depends(get_session)) -> dict:
    ctx = await build_context(session, ruleset_id)
    include = normalize_include(payload.include_statuses)
    candidates = [Course.from_dict({**c.model_dump(), "status": Status.PASSED.value}) for c in payload.candidates]
    return simulate(
        ctx.ruleset,
        ctx.courses,
        candidates,
        include_statuses=include,
        gate_states=ctx.gate_states,
        active_flags=ctx.active_flags,
    )
