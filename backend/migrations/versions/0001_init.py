"""initial schema: rulesets, buckets, gates, gate_records, courses, settings

Revision ID: 0001_init
Revises:
Create Date: 2026-12-30

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_init"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
credits_type = sa.Numeric(6, 2)


def upgrade() -> None:
    op.create_table(
        "rulesets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("applicable_year", sa.String(16), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("total_min_credits", credits_type, nullable=False),
        sa.Column("extra_credit_flags", json_type, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("source_file", sa.String(255), nullable=True),
        sa.Column("content_hash", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "buckets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "ruleset_id",
            sa.Integer(),
            sa.ForeignKey("rulesets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("bucket_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("parent_id", sa.String(64), nullable=True),
        sa.Column("min_credits", credits_type, nullable=True),
        sa.Column("max_credits", credits_type, nullable=True),
        sa.Column("min_courses", sa.Integer(), nullable=True),
        sa.Column("max_courses", sa.Integer(), nullable=True),
        sa.Column("filter", json_type, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("counts_toward_total", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("overflow_target", sa.String(64), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("kind", sa.String(16), nullable=False, server_default="pool"),
        sa.Column("allocation_scope", json_type, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("ruleset_id", "bucket_id", name="uq_bucket_ruleset_id"),
    )

    op.create_table(
        "gates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "ruleset_id",
            sa.Integer(),
            sa.ForeignKey("rulesets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("gate_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("course_code", sa.String(64), nullable=True),
        sa.Column("course_names", json_type, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.UniqueConstraint("ruleset_id", "gate_id", name="uq_gate_ruleset_id"),
    )

    op.create_table(
        "gate_records",
        sa.Column("gate_id", sa.String(64), primary_key=True),
        sa.Column("passed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "courses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("course_code", sa.String(64), nullable=False, server_default=""),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("credits", credits_type, nullable=False, server_default="0"),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("tags", json_type, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("status", sa.String(16), nullable=False, server_default="PLANNED"),
        sa.Column("semester", sa.String(16), nullable=True),
        sa.Column("prerequisites", json_type, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_courses_category", "courses", ["category"])
    op.create_index("ix_courses_status", "courses", ["status"])
    op.create_index("ix_courses_course_code", "courses", ["course_code"])

    op.create_table(
        "settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", json_type, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("settings")
    op.drop_index("ix_courses_course_code", table_name="courses")
    op.drop_index("ix_courses_status", table_name="courses")
    op.drop_index("ix_courses_category", table_name="courses")
    op.drop_table("courses")
    op.drop_table("gate_records")
    op.drop_table("gates")
    op.drop_table("buckets")
    op.drop_table("rulesets")
