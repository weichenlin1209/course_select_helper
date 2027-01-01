"""Public NCHU timetable sync and personal semester schedule placements."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit.types import Status
from ..db import get_session
from ..models import CourseRow, ScheduleEntry
from ..schemas import (
    ConflictOut,
    CourseOut,
    PlacementIn,
    PlacementOut,
    TimetableCandidateOut,
    TimetableOut,
    TimetableSyncIn,
)
from ..services import nchu_timetable as nt

router = APIRouter(prefix="/api/timetable", tags=["timetable"])


def _year(raw: str) -> str:
    try:
        return nt.normalize_year(raw)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


def _slot_pairs(slots: list[dict[str, Any]]) -> set[tuple[int, str]]:
    out: set[tuple[int, str]] = set()
    for item in slots or []:
        day = int(item["day"])
        for p in item.get("periods") or []:
            out.add((day, str(p)))
    return out


def _conflicts(entries: list[ScheduleEntry], courses: dict[int, CourseRow]) -> list[ConflictOut]:
    buckets: dict[tuple[int, str], list[tuple[int, str]]] = {}
    for e in entries:
        name = courses[e.course_id].name if e.course_id in courses else f"#{e.course_id}"
        for day, period in _slot_pairs(e.slots):
            buckets.setdefault((day, period), []).append((e.course_id, name))
    out: list[ConflictOut] = []
    for (day, period), people in sorted(buckets.items()):
        if len(people) > 1:
            out.append(ConflictOut(
                day=day,
                period=period,
                course_ids=[c for c, _ in people],
                course_names=[n for _, n in people],
            ))
    return out


def _placement_out(entry: ScheduleEntry, course_status: str | None = None) -> PlacementOut:
    return PlacementOut(
        id=entry.id,
        semester=entry.semester,
        course_id=entry.course_id,
        slots=list(entry.slots or []),
        classroom=entry.classroom,
        source=entry.source,
        course_status=course_status,
    )


@router.post("/sync")
async def sync_timetable(
    payload: TimetableSyncIn, session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    """Fetch public class times for Todo (PLANNED) courses and cache them."""
    year = _year(payload.year)
    stmt = select(CourseRow).order_by(CourseRow.course_code, CourseRow.id)
    if payload.course_ids is not None:
        stmt = stmt.where(CourseRow.id.in_(payload.course_ids))
    else:
        stmt = stmt.where(CourseRow.status == Status.PLANNED.value, CourseRow.course_code != "")
    rows = list((await session.scalars(stmt)).all())

    synced: list[dict[str, Any]] = []
    not_found: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for course in rows:
        try:
            result = await asyncio.to_thread(nt.fetch_class_time, year, course.course_code)
        except (ValueError, RuntimeError) as e:
            failed.append({"course_id": course.id, "course_code": course.course_code, "reason": str(e)})
            continue
        if not result["rows"]:
            not_found.append({"course_id": course.id, "course_code": course.course_code})
            continue
        info = result["rows"][0]
        course.timetable_info = info
        course.timetable_synced_at = datetime.now(timezone.utc)
        synced.append({
            "course_id": course.id,
            "course_code": course.course_code,
            "lookup_code": info["lookup_code"],
            "class_time_raw": info["class_time_raw"],
            "class_time": info["class_time"],
            "slots": info["slots"],
        })
    await session.commit()
    return {"year": year, "scanned": len(rows), "synced": synced, "not_found": not_found, "failed": failed}


@router.get("", response_model=TimetableOut)
async def get_timetable(
    year: str = Query(default="1152", description="學年期，例 1152 或 115-1"),
    session: AsyncSession = Depends(get_session),
) -> TimetableOut:
    """Sidebar candidates (Todo or already placed) + placements + conflicts for a semester."""
    y = _year(year)
    courses = {c.id: c for c in (await session.scalars(select(CourseRow))).all()}
    entries = list((await session.scalars(
        select(ScheduleEntry).where(ScheduleEntry.semester == y).order_by(ScheduleEntry.id)
    )).all())
    placed_ids = {e.course_id for e in entries}
    candidates = sorted(
        (c for c in courses.values() if c.status == Status.PLANNED.value or c.id in placed_ids),
        key=lambda c: (c.course_code, c.name, c.id),
    )
    return TimetableOut(
        year=y,
        candidates=[
            TimetableCandidateOut(
                course=CourseOut.model_validate(c.to_dict()),
                placement=next((_placement_out(e, c.status) for e in entries if e.course_id == c.id), None),
            )
            for c in candidates
        ],
        placements=[_placement_out(e, courses[e.course_id].status if e.course_id in courses else None) for e in entries],
        conflicts=_conflicts(entries, courses),
    )


@router.put("/placements", response_model=PlacementOut)
async def put_placement(
    payload: PlacementIn, session: AsyncSession = Depends(get_session)
) -> PlacementOut:
    """Place a course into the timetable (does not change course status)."""
    y = _year(payload.year)
    course = await session.get(CourseRow, payload.course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="course not found")

    if payload.slots is not None:
        slots = [s.model_dump() for s in payload.slots]
        source = payload.source
        classroom = None
    else:
        info = course.timetable_info or {}
        cached = info.get("slots") or []
        if not cached:
            raise HTTPException(status_code=422, detail="尚未爬取該課上課時間，請先執行「爬取上課時間」")
        slots = cached
        source = "scraped"
        classroom = info.get("classroom") or None

    stmt = select(ScheduleEntry).where(
        ScheduleEntry.semester == y, ScheduleEntry.course_id == course.id
    )
    entry = (await session.scalars(stmt)).first()
    if entry is None:
        entry = ScheduleEntry(semester=y, course_id=course.id)
        session.add(entry)
    entry.slots = slots
    entry.classroom = classroom
    entry.source = source

    await session.commit()
    await session.refresh(entry)
    return _placement_out(entry, course.status)


@router.delete("/placements/{course_id}", status_code=204)
async def delete_placement(
    course_id: int,
    year: str = Query(..., description="學年期"),
    session: AsyncSession = Depends(get_session),
) -> None:
    y = _year(year)
    await session.execute(
        delete(ScheduleEntry).where(ScheduleEntry.semester == y, ScheduleEntry.course_id == course_id)
    )
    await session.commit()


@router.delete("/placements")
async def clear_placements(
    year: str = Query(..., description="學年期"),
    session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    y = _year(year)
    res = await session.execute(delete(ScheduleEntry).where(ScheduleEntry.semester == y))
    await session.commit()
    return {"deleted": res.rowcount or 0}
