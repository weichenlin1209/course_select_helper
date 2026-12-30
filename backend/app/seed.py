"""Idempotent seed import and DB -> engine-type loaders.

Seeding is driven by ``source_file``: a seed JSON that has already been imported
is never re-applied, so rules edited through the API survive container restarts.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from .audit.types import Course, RuleSet
from .config import settings
from .models import BucketRow, CourseRow, GateRecord, GateRow, Ruleset, SettingRow

ACTIVE_FLAGS_KEY = "active_flags"


def content_hash(data: dict[str, Any]) -> str:
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def canonical_ruleset_hash(data: dict[str, Any]) -> str:
    """Hash of the *normalized* rule content (ignores id / is_active / timestamps).

    Seeding, API edits and backup import all compare this value, so a backup
    taken from a freshly seeded database never re-creates its ruleset.
    """
    normalized = RuleSet.from_dict(data).to_dict()
    normalized.pop("id", None)
    # Order must not create phantom duplicates: buckets/gates are identified by
    # their stable IDs, and DB load order may differ (e.g. same-priority rows).
    normalized["buckets"] = sorted(normalized.get("buckets", []), key=lambda b: b.get("bucket_id", ""))
    normalized["gates"] = sorted(normalized.get("gates", []), key=lambda g: g.get("gate_id", ""))
    return content_hash(normalized)


def ruleset_from_row(row: Ruleset) -> RuleSet:
    return RuleSet.from_dict(row.to_dict(), ruleset_id=row.id)


def course_from_row(row: CourseRow) -> Course:
    return Course.from_dict(row.to_dict())


async def active_ruleset(session: AsyncSession) -> Ruleset:
    stmt = select(Ruleset).where(Ruleset.is_active.is_(True)).options(selectinload(Ruleset.buckets), selectinload(Ruleset.gates))
    row = (await session.scalars(stmt)).first()
    if row is None:
        row = await activate_first_ruleset(session)
    return row


async def activate_first_ruleset(session: AsyncSession) -> Ruleset:
    stmt = select(Ruleset).order_by(Ruleset.id).options(selectinload(Ruleset.buckets), selectinload(Ruleset.gates))
    row = (await session.scalars(stmt)).first()
    if row is None:
        raise RuntimeError("no ruleset present; run the seed step first")
    row.is_active = True
    await session.flush()
    return row


async def ensure_gate_records(session: AsyncSession) -> None:
    gate_ids = set((await session.scalars(select(GateRow.gate_id).distinct())).all())
    existing = set((await session.scalars(select(GateRecord.gate_id))).all())
    for gate_id in sorted(gate_ids - existing):
        session.add(GateRecord(gate_id=gate_id, passed=False))
    await session.flush()


async def seed_rulesets(session: AsyncSession, seeds_dir: Path | str | None = None) -> list[str]:
    """Import every ``seeds/rules_*.json`` that has not been imported yet. Returns what was created."""
    directory = Path(seeds_dir) if seeds_dir else Path(settings.seeds_dir)
    created: list[str] = []
    for path in sorted(directory.glob("rules_*.json")):
        source = f"seeds/{path.name}"
        already = await session.scalar(select(Ruleset.id).where(Ruleset.source_file == source))
        if already is not None:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        parsed = RuleSet.from_dict(data)  # validates references before touching the DB
        any_active = await session.scalar(select(Ruleset.id).where(Ruleset.is_active.is_(True)).limit(1))
        row = Ruleset(
            schema_version=parsed.schema_version,
            applicable_year=parsed.applicable_year,
            name=parsed.name,
            total_min_credits=parsed.total_min_credits,
            extra_credit_flags={k: float(v) for k, v in parsed.extra_credit_flags.items()},
            is_active=any_active is None,
            source_file=source,
            content_hash=canonical_ruleset_hash(data),
        )
        row.buckets = [BucketRow(**b.to_dict()) for b in parsed.buckets]
        row.gates = [GateRow(**g.to_dict()) for g in parsed.gates]
        session.add(row)
        created.append(source)
    await session.flush()
    await ensure_gate_records(session)
    if await session.scalar(select(Ruleset.id).where(Ruleset.is_active.is_(True)).limit(1)) is None:
        await activate_first_ruleset(session)
    await session.commit()
    return created


async def load_gate_states(session: AsyncSession) -> dict[str, bool]:
    rows = (await session.scalars(select(GateRecord))).all()
    return {r.gate_id: bool(r.passed) for r in rows}


async def load_setting(session: AsyncSession, key: str, default: Any = None) -> Any:
    row = await session.get(SettingRow, key)
    return default if row is None else row.value


async def save_setting(session: AsyncSession, key: str, value: Any) -> None:
    row = await session.get(SettingRow, key)
    if row is None:
        session.add(SettingRow(key=key, value=value))
    else:
        row.value = value
    await session.flush()


async def load_courses(session: AsyncSession) -> list[Course]:
    rows = (await session.scalars(select(CourseRow).order_by(CourseRow.id))).all()
    return [course_from_row(r) for r in rows]


async def main() -> None:
    from .db import SessionLocal

    async with SessionLocal() as session:
        created = await seed_rulesets(session)
        print("seeded:", created or "nothing new")


if __name__ == "__main__":
    asyncio.run(main())
