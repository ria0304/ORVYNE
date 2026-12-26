"""Dynamic city development districts, buildings and projects."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0035_dynamic_city_development"
down_revision = "0034_world_simulation_framework"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("city_districts"):
        op.create_table(
            "city_districts",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("district_id", sa.String(96), nullable=False),
            sa.Column("destination_id", sa.String(120), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("district_type", sa.String(32), nullable=False, server_default="mixed"),
            sa.Column("population", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("development_level", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("land_value", sa.Integer(), nullable=False, server_default="1000"),
            sa.Column("attractiveness", sa.Float(), nullable=False, server_default="0.5"),
            sa.Column("infrastructure_score", sa.Float(), nullable=False, server_default="0.5"),
            sa.Column("residential_capacity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("commercial_capacity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("growth_rate", sa.Float(), nullable=False, server_default="0"),
            sa.Column("last_updated_day", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("district_metadata", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("district_id"),
            sa.UniqueConstraint("destination_id", name="ux_city_district_destination"),
        )
        op.create_index("ix_city_districts_district_id", "city_districts", ["district_id"])
        op.create_index("ix_city_districts_destination_id", "city_districts", ["destination_id"])
        op.create_index("ix_city_district_type", "city_districts", ["district_type"])

    if not _has_table("city_buildings"):
        op.create_table(
            "city_buildings",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("building_id", sa.String(128), nullable=False),
            sa.Column("district_id", sa.String(96), nullable=False),
            sa.Column("destination_id", sa.String(120), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("building_type", sa.String(32), nullable=False, server_default="civic"),
            sa.Column("level", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("status", sa.String(24), nullable=False, server_default="operational"),
            sa.Column("capacity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("residents", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("jobs", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("condition", sa.Float(), nullable=False, server_default="1"),
            sa.Column("construction_started_day", sa.Integer(), nullable=True),
            sa.Column("completed_day", sa.Integer(), nullable=True),
            sa.Column("owner_user_id", sa.String(255), nullable=True),
            sa.Column("building_metadata", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("building_id"),
        )
        op.create_index("ix_city_buildings_building_id", "city_buildings", ["building_id"])
        op.create_index("ix_city_building_district", "city_buildings", ["district_id"])
        op.create_index("ix_city_building_type", "city_buildings", ["building_type"])
        op.create_index("ix_city_building_status", "city_buildings", ["status"])

    if not _has_table("city_development_projects"):
        op.create_table(
            "city_development_projects",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("project_id", sa.String(96), nullable=False),
            sa.Column("district_id", sa.String(96), nullable=False),
            sa.Column("destination_id", sa.String(120), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("project_type", sa.String(32), nullable=False, server_default="civic"),
            sa.Column("building_type", sa.String(32), nullable=False, server_default="civic"),
            sa.Column("status", sa.String(24), nullable=False, server_default="active"),
            sa.Column("priority", sa.Float(), nullable=False, server_default="0.5"),
            sa.Column("required_progress", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("current_progress", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("required_credits", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("funded_credits", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("contributor_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("initiated_by", sa.String(255), nullable=True),
            sa.Column("auto_generated", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_day", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("started_day", sa.Integer(), nullable=True),
            sa.Column("completed_day", sa.Integer(), nullable=True),
            sa.Column("building_id", sa.String(128), nullable=True),
            sa.Column("project_metadata", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("project_id"),
        )
        op.create_index("ix_city_development_projects_project_id", "city_development_projects", ["project_id"])
        op.create_index("ix_city_development_projects_destination_id", "city_development_projects", ["destination_id"])
        op.create_index("ix_city_development_projects_initiated_by", "city_development_projects", ["initiated_by"])
        op.create_index("ix_city_development_projects_building_id", "city_development_projects", ["building_id"])
        op.create_index("ix_city_project_district_status", "city_development_projects", ["district_id", "status"])
        op.create_index("ix_city_project_status", "city_development_projects", ["status"])

    if not _has_table("city_development_days"):
        op.create_table(
            "city_development_days",
            sa.Column("day_index", sa.Integer(), nullable=False),
            sa.Column("processed_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("summary", sa.JSON(), nullable=False),
            sa.PrimaryKeyConstraint("day_index"),
        )


def downgrade() -> None:
    for table in (
        "city_development_days",
        "city_development_projects",
        "city_buildings",
        "city_districts",
    ):
        if _has_table(table):
            op.drop_table(table)
