"""add course timetable cache and schedule_entries

Revision ID: 0002_schedule
Revises: 0001_init
Create Date: 2026-12-30

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_schedule"
down_revision: Union[str, None] = "0001_init"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("courses", sa.Column("timetable_info", json_type, nullable=True))
    op.add_column("courses", sa.Column("timetable_synced_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "schedule_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("semester", sa.String(16), nullable=False),
        sa.Column(
            "course_id",
            sa.Integer(),
            sa.ForeignKey("courses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slots", json_type, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("classroom", sa.String(255), nullable=True),
        sa.Column("source", sa.String(16), nullable=False, server_default="scraped"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("semester", "course_id", name="uq_schedule_semester_course"),
    )
    op.create_index("ix_schedule_entries_semester", "schedule_entries", ["semester"])


def downgrade() -> None:
    op.drop_index("ix_schedule_entries_semester", table_name="schedule_entries")
    op.drop_table("schedule_entries")
    op.drop_column("courses", "timetable_synced_at")
    op.drop_column("courses", "timetable_info")
