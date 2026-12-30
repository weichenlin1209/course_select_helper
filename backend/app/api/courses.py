"""Course CRUD (personal records)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit.types import Category, Status
from ..db import get_session
from ..models import CourseRow
from ..schemas import CourseCreate, CourseOut, CourseUpdate

router = APIRouter(prefix="/api/courses", tags=["courses"])


def _apply(row: CourseRow, data: CourseCreate | CourseUpdate) -> None:
    row.course_code = data.course_code.strip()
    row.name = data.name
    row.credits = data.credits
    row.category = data.category
    row.tags = list(data.tags)
    row.status = data.status
    row.semester = data.semester
    row.prerequisites = list(data.prerequisites)
    row.notes = data.notes


@router.get("", response_model=list[CourseOut])
async def list_courses(
    category: Category | None = None,
    semester: str | None = None,
    status: Status | None = None,
    q: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> list[CourseOut]:
    stmt = select(CourseRow).order_by(CourseRow.semester.desc().nulls_last(), CourseRow.id)
    if category is not None:
        stmt = stmt.where(CourseRow.category == category.value)
    if semester:
        stmt = stmt.where(CourseRow.semester == semester)
    if status is not None:
        stmt = stmt.where(CourseRow.status == status.value)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where((CourseRow.name.ilike(like)) | (CourseRow.course_code.ilike(like)))
    rows = (await session.scalars(stmt)).all()
    return [CourseOut.model_validate(r.to_dict()) for r in rows]


@router.post("", response_model=CourseOut, status_code=201)
async def create_course(payload: CourseCreate, session: AsyncSession = Depends(get_session)) -> CourseOut:
    row = CourseRow()
    _apply(row, payload)
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return CourseOut.model_validate(row.to_dict())


@router.put("/{course_id}", response_model=CourseOut)
async def update_course(course_id: int, payload: CourseUpdate, session: AsyncSession = Depends(get_session)) -> CourseOut:
    row = await session.get(CourseRow, course_id)
    if row is None:
        raise HTTPException(status_code=404, detail="course not found")
    _apply(row, payload)
    await session.commit()
    await session.refresh(row)
    return CourseOut.model_validate(row.to_dict())


@router.patch("/{course_id}/status", response_model=CourseOut)
async def set_status(course_id: int, status: Status, session: AsyncSession = Depends(get_session)) -> CourseOut:
    """Quick status toggle used by the kanban cards."""
    row = await session.get(CourseRow, course_id)
    if row is None:
        raise HTTPException(status_code=404, detail="course not found")
    row.status = status.value
    await session.commit()
    await session.refresh(row)
    return CourseOut.model_validate(row.to_dict())


@router.delete("/{course_id}", status_code=204)
async def delete_course(course_id: int, session: AsyncSession = Depends(get_session)) -> None:
    row = await session.get(CourseRow, course_id)
    if row is None:
        raise HTTPException(status_code=404, detail="course not found")
    await session.delete(row)
    await session.commit()
