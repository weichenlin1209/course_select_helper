"""Boolean gates (English proficiency, senior project) and personal settings."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..db import get_session
from ..models import GateRecord, Ruleset, SettingRow
from ..schemas import GatePatch, GateStateOut, SettingsOut, SettingsPatch
from ..seed import ACTIVE_FLAGS_KEY

router = APIRouter(prefix="/api", tags=["gates"])


async def _active(session: AsyncSession) -> Ruleset:
    row = (await session.scalars(select(Ruleset).where(Ruleset.is_active.is_(True)).options(selectinload(Ruleset.gates)))).first()
    if row is None:
        raise HTTPException(status_code=404, detail="no active ruleset")
    return row


async def _gate_states(session: AsyncSession) -> dict[str, bool]:
    rows = (await session.scalars(select(GateRecord))).all()
    return {r.gate_id: bool(r.passed) for r in rows}


@router.get("/gates", response_model=list[GateStateOut])
async def list_gates(session: AsyncSession = Depends(get_session)) -> list[GateStateOut]:
    ruleset = await _active(session)
    states = await _gate_states(session)
    return [
        GateStateOut(
            gate_id=g.gate_id,
            name=g.name,
            course_code=g.course_code,
            course_names=list(g.course_names or []),
            passed=states.get(g.gate_id, False),
        )
        for g in ruleset.gates
    ]


@router.patch("/gates/{gate_id}", response_model=GateStateOut)
async def set_gate(gate_id: str, payload: GatePatch, session: AsyncSession = Depends(get_session)) -> GateStateOut:
    ruleset = await _active(session)
    gate = next((g for g in ruleset.gates if g.gate_id == gate_id), None)
    if gate is None:
        raise HTTPException(status_code=404, detail="gate not found")
    record = await session.get(GateRecord, gate_id)
    if record is None:
        record = GateRecord(gate_id=gate_id, passed=payload.passed)
        session.add(record)
    else:
        record.passed = payload.passed
    await session.commit()
    return GateStateOut(
        gate_id=gate.gate_id,
        name=gate.name,
        course_code=gate.course_code,
        course_names=list(gate.course_names or []),
        passed=payload.passed,
    )


@router.get("/settings", response_model=SettingsOut)
async def get_settings(session: AsyncSession = Depends(get_session)) -> SettingsOut:
    row = await session.get(SettingRow, ACTIVE_FLAGS_KEY)
    return SettingsOut(active_flags=list(row.value) if row is not None and row.value else [])


@router.put("/settings", response_model=SettingsOut)
async def put_settings(payload: SettingsPatch, session: AsyncSession = Depends(get_session)) -> SettingsOut:
    flags = sorted({str(f) for f in (payload.active_flags or [])})
    row = await session.get(SettingRow, ACTIVE_FLAGS_KEY)
    if row is None:
        session.add(SettingRow(key=ACTIVE_FLAGS_KEY, value=flags))
    else:
        row.value = flags
    await session.commit()
    return SettingsOut(active_flags=flags)
