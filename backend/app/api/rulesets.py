"""Ruleset inspection, editing and version switching (public rule data)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..audit.types import RuleSet
from ..db import get_session
from ..models import BucketRow, GateRow, Ruleset
from ..schemas import RuleSetIn, RuleSetOut, RuleSetSummaryOut
from ..seed import canonical_ruleset_hash, ensure_gate_records

router = APIRouter(prefix="/api/rulesets", tags=["rulesets"])


def _summary(row: Ruleset) -> dict:
    return {
        "id": row.id,
        "schema_version": row.schema_version,
        "applicable_year": row.applicable_year,
        "name": row.name,
        "total_min_credits": float(row.total_min_credits),
        "extra_credit_flags": dict(row.extra_credit_flags or {}),
        "is_active": row.is_active,
        "source_file": row.source_file,
        "content_hash": row.content_hash,
        "bucket_count": len(row.buckets),
        "gate_count": len(row.gates),
    }


async def _load(session: AsyncSession, ruleset_id: int) -> Ruleset:
    stmt = select(Ruleset).where(Ruleset.id == ruleset_id).options(selectinload(Ruleset.buckets), selectinload(Ruleset.gates))
    row = (await session.scalars(stmt)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="ruleset not found")
    return row


def _apply(row: Ruleset, payload: RuleSetIn) -> None:
    # Validate through the pure engine types before touching the DB.
    try:
        parsed = RuleSet.from_dict(payload.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    row.schema_version = parsed.schema_version
    row.applicable_year = parsed.applicable_year
    row.name = parsed.name
    row.total_min_credits = parsed.total_min_credits
    row.extra_credit_flags = {k: float(v) for k, v in parsed.extra_credit_flags.items()}
    row.buckets = [BucketRow(**b.to_dict()) for b in parsed.buckets]
    row.gates = [GateRow(**g.to_dict()) for g in parsed.gates]
    row.content_hash = canonical_ruleset_hash(payload.model_dump())


@router.get("", response_model=list[RuleSetSummaryOut])
async def list_rulesets(session: AsyncSession = Depends(get_session)) -> list[RuleSetSummaryOut]:
    stmt = (
        select(Ruleset)
        .options(selectinload(Ruleset.buckets), selectinload(Ruleset.gates))
        .order_by(Ruleset.is_active.desc(), Ruleset.applicable_year.desc(), Ruleset.id)
    )
    rows = (await session.scalars(stmt)).all()
    return [RuleSetSummaryOut.model_validate(_summary(r)) for r in rows]


@router.post("", response_model=RuleSetOut, status_code=201)
async def create_ruleset(payload: RuleSetIn, session: AsyncSession = Depends(get_session)) -> RuleSetOut:
    row = Ruleset()
    _apply(row, payload)
    row.is_active = False
    session.add(row)
    await session.flush()
    await ensure_gate_records(session)
    await session.commit()
    return RuleSetOut.model_validate({**_summary(row), "buckets": [b.to_dict() for b in row.buckets], "gates": [g.to_dict() for g in row.gates]})


@router.get("/active", response_model=RuleSetOut)
async def get_active_ruleset(session: AsyncSession = Depends(get_session)) -> RuleSetOut:
    row = (await session.scalars(select(Ruleset).where(Ruleset.is_active.is_(True)).options(selectinload(Ruleset.buckets), selectinload(Ruleset.gates)))).first()
    if row is None:
        raise HTTPException(status_code=404, detail="no active ruleset")
    return RuleSetOut.model_validate({**_summary(row), "buckets": [b.to_dict() for b in row.buckets], "gates": [g.to_dict() for g in row.gates]})


@router.get("/{ruleset_id}", response_model=RuleSetOut)
async def get_ruleset(ruleset_id: int, session: AsyncSession = Depends(get_session)) -> RuleSetOut:
    row = await _load(session, ruleset_id)
    return RuleSetOut.model_validate({**_summary(row), "buckets": [b.to_dict() for b in row.buckets], "gates": [g.to_dict() for g in row.gates]})


@router.put("/{ruleset_id}", response_model=RuleSetOut)
async def update_ruleset(ruleset_id: int, payload: RuleSetIn, session: AsyncSession = Depends(get_session)) -> RuleSetOut:
    row = await _load(session, ruleset_id)
    _apply(row, payload)
    await session.flush()
    await ensure_gate_records(session)
    await session.commit()
    row = await _load(session, ruleset_id)
    return RuleSetOut.model_validate({**_summary(row), "buckets": [b.to_dict() for b in row.buckets], "gates": [g.to_dict() for g in row.gates]})


@router.post("/{ruleset_id}/activate", response_model=RuleSetOut)
async def activate_ruleset(ruleset_id: int, session: AsyncSession = Depends(get_session)) -> RuleSetOut:
    row = await _load(session, ruleset_id)
    for other in (await session.scalars(select(Ruleset).where(Ruleset.is_active.is_(True)))).all():
        other.is_active = False
    row.is_active = True
    await session.commit()
    return RuleSetOut.model_validate({**_summary(row), "buckets": [b.to_dict() for b in row.buckets], "gates": [g.to_dict() for g in row.gates]})


@router.delete("/{ruleset_id}", status_code=204)
async def delete_ruleset(ruleset_id: int, session: AsyncSession = Depends(get_session)) -> None:
    row = await _load(session, ruleset_id)
    total = await session.scalar(select(func.count()).select_from(Ruleset)) or 0
    if total <= 1:
        raise HTTPException(status_code=400, detail="cannot delete the last ruleset")
    was_active = row.is_active
    await session.delete(row)
    await session.flush()
    if was_active:
        nxt = (await session.scalars(select(Ruleset).order_by(Ruleset.id))).first()
        if nxt is not None:
            nxt.is_active = True
    await session.commit()
