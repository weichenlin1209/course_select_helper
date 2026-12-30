"""Personal backup: JSON (courses + gates + settings + ruleset snapshot) and CSV (courses)."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..db import get_session
from ..models import BucketRow, CourseRow, GateRecord, GateRow, Ruleset, SettingRow
from ..schemas import CourseBase, ImportResult
from ..seed import ACTIVE_FLAGS_KEY, canonical_ruleset_hash, ensure_gate_records

router = APIRouter(prefix="/api", tags=["backup"])

CSV_COLUMNS = ["course_code", "name", "credits", "category", "tags", "status", "semester", "prerequisites", "notes"]
BACKUP_FORMAT = "course-helper/backup"


def _course_key(data: dict[str, Any]) -> tuple[str, str, str | None]:
    code = (data.get("course_code") or "").strip()
    name = (data.get("name") or "").strip()
    return (code or f"name:{name}", name, (data.get("semester") or None))


def _course_key_row(row: CourseRow) -> tuple[str, str, str | None]:
    return ((row.course_code or "").strip() or f"name:{row.name.strip()}", row.name.strip(), row.semester)


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


async def _active_snapshot(session: AsyncSession) -> dict[str, Any]:
    row = (await session.scalars(select(Ruleset).where(Ruleset.is_active.is_(True)).options(selectinload(Ruleset.buckets), selectinload(Ruleset.gates)))).first()
    if row is None:
        raise HTTPException(status_code=404, detail="no active ruleset")
    return row.to_dict()


@router.get("/export")
async def export_backup(format: str = Query(default="json", pattern="^(json|csv)$"), session: AsyncSession = Depends(get_session)) -> Response:
    rows = (await session.scalars(select(CourseRow).order_by(CourseRow.id))).all()
    if format == "csv":
        buf = io.StringIO()
        buf.write("\ufeff")  # BOM so Excel opens UTF-8 correctly
        writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for r in rows:
            d = r.to_dict()
            writer.writerow(
                {
                    "course_code": d["course_code"],
                    "name": d["name"],
                    "credits": d["credits"],
                    "category": d["category"],
                    "tags": "|".join(d["tags"]),
                    "status": d["status"],
                    "semester": d["semester"] or "",
                    "prerequisites": "|".join(d["prerequisites"]),
                    "notes": d["notes"] or "",
                }
            )
        return PlainTextResponse(
            buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="course-helper-{_stamp()}.csv"'},
        )

    gates = {r.gate_id: bool(r.passed) for r in (await session.scalars(select(GateRecord))).all()}
    settings_row = await session.get(SettingRow, ACTIVE_FLAGS_KEY)
    payload = {
        "format": BACKUP_FORMAT,
        "version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "ruleset": await _active_snapshot(session),
        "settings": {"active_flags": list(settings_row.value) if settings_row is not None and settings_row.value else []},
        "gates": gates,
        "courses": [r.to_dict() for r in rows],
    }
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="course-helper-{_stamp()}.json"'},
    )


def _split(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split("|") if v.strip()]


async def _upsert_courses(session: AsyncSession, items: list[dict[str, Any]]) -> tuple[int, int]:
    existing = (await session.scalars(select(CourseRow))).all()
    index = {_course_key_row(r): r for r in existing}
    created = updated = 0
    for raw in items:
        data = CourseBase.model_validate(raw).model_dump()
        key = _course_key(data)
        row = index.get(key)
        if row is None:
            row = CourseRow()
            created += 1
            index[key] = row
        else:
            updated += 1
        row.course_code = data["course_code"]
        row.name = data["name"]
        row.credits = data["credits"]
        row.category = data["category"]
        row.tags = data["tags"]
        row.status = data["status"]
        row.semester = data["semester"]
        row.prerequisites = data["prerequisites"]
        row.notes = data["notes"]
        if row.id is None:
            session.add(row)
    await session.flush()
    return created, updated


@router.post("/import", response_model=ImportResult)
async def import_backup(payload: dict[str, Any], session: AsyncSession = Depends(get_session)) -> ImportResult:
    courses = payload.get("courses")
    if not isinstance(courses, list):
        raise HTTPException(status_code=422, detail="payload must contain a 'courses' list")
    created, updated = await _upsert_courses(session, [c for c in courses if isinstance(c, dict)])

    gates_updated = 0
    gates = payload.get("gates")
    if isinstance(gates, dict):
        for gate_id, passed in gates.items():
            record = await session.get(GateRecord, str(gate_id))
            if record is None:
                session.add(GateRecord(gate_id=str(gate_id), passed=bool(passed)))
            else:
                record.passed = bool(passed)
            gates_updated += 1
        await session.flush()

    settings = payload.get("settings")
    if isinstance(settings, dict) and isinstance(settings.get("active_flags"), list):
        row = await session.get(SettingRow, ACTIVE_FLAGS_KEY)
        flags = [str(f) for f in settings["active_flags"]]
        if row is None:
            session.add(SettingRow(key=ACTIVE_FLAGS_KEY, value=flags))
        else:
            row.value = flags

    ruleset_created = ruleset_activated = False
    snapshot = payload.get("ruleset")
    if isinstance(snapshot, dict) and snapshot.get("buckets"):
        from ..audit.types import RuleSet

        parsed = RuleSet.from_dict(snapshot)
        digest = canonical_ruleset_hash(snapshot)
        duplicate = await session.scalar(select(Ruleset.id).where(Ruleset.content_hash == digest))
        if duplicate is None:
            any_active = await session.scalar(select(Ruleset.id).where(Ruleset.is_active.is_(True)).limit(1))
            row = Ruleset(
                schema_version=parsed.schema_version,
                applicable_year=parsed.applicable_year,
                name=parsed.name,
                total_min_credits=parsed.total_min_credits,
                extra_credit_flags={k: float(v) for k, v in parsed.extra_credit_flags.items()},
                is_active=any_active is None,
                source_file=None,
                content_hash=digest,
            )
            row.buckets = [BucketRow(**b.to_dict()) for b in parsed.buckets]
            row.gates = [GateRow(**g.to_dict()) for g in parsed.gates]
            session.add(row)
            ruleset_created = True
            ruleset_activated = any_active is None
        await session.flush()
        await ensure_gate_records(session)

    await session.commit()
    return ImportResult(
        courses_created=created,
        courses_updated=updated,
        gates_updated=gates_updated,
        ruleset_created=ruleset_created,
        ruleset_activated=ruleset_activated,
    )


@router.post("/import/csv", response_model=ImportResult)
async def import_csv(payload: dict[str, Any], session: AsyncSession = Depends(get_session)) -> ImportResult:
    text = payload.get("csv")
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(status_code=422, detail="payload must contain a 'csv' string")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    missing = [c for c in CSV_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise HTTPException(status_code=422, detail=f"CSV missing columns: {missing}")
    items = []
    for row in reader:
        items.append(
            {
                "course_code": row.get("course_code") or "",
                "name": row.get("name") or "",
                "credits": float(row.get("credits") or 0),
                "category": row.get("category") or "ELECTIVE",
                "tags": _split(row.get("tags")),
                "status": row.get("status") or "PLANNED",
                "semester": row.get("semester") or None,
                "prerequisites": _split(row.get("prerequisites")),
                "notes": row.get("notes") or None,
            }
        )
    created, updated = await _upsert_courses(session, items)
    await session.commit()
    return ImportResult(courses_created=created, courses_updated=updated, gates_updated=0, ruleset_created=False, ruleset_activated=False)
