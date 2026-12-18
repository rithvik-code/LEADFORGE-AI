"""advanced intelligence tables

Revision ID: a1b2c3d4e5f6
Revises: 0de834989576
Create Date: 2026-12-18 02:30:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "0de834989576"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "lead_intelligence_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("lead_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("actor", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["lead_id"], ["leads.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_lead_intelligence_events_event_type"), "lead_intelligence_events", ["event_type"], unique=False)
    op.create_index(op.f("ix_lead_intelligence_events_lead_id"), "lead_intelligence_events", ["lead_id"], unique=False)

    op.create_table(
        "lead_experiments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("lead_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("overrides", sa.JSON(), nullable=False),
        sa.Column("original_score", sa.Integer(), nullable=True),
        sa.Column("original_classification", sa.String(length=24), nullable=True),
        sa.Column("hypothetical_score", sa.Integer(), nullable=True),
        sa.Column("hypothetical_classification", sa.String(length=24), nullable=True),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["lead_id"], ["leads.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_lead_experiments_lead_id"), "lead_experiments", ["lead_id"], unique=False)

    op.create_table(
        "identity_matches",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("lead_a_id", sa.String(length=36), nullable=False),
        sa.Column("lead_b_id", sa.String(length=36), nullable=False),
        sa.Column("relationship_type", sa.String(length=40), nullable=False),
        sa.Column("relationship_types", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("reviewed_by", sa.String(length=120), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["lead_a_id"], ["leads.id"]),
        sa.ForeignKeyConstraint(["lead_b_id"], ["leads.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_identity_matches_lead_a_id"), "identity_matches", ["lead_a_id"], unique=False)
    op.create_index(op.f("ix_identity_matches_lead_b_id"), "identity_matches", ["lead_b_id"], unique=False)
    op.create_index(op.f("ix_identity_matches_status"), "identity_matches", ["status"], unique=False)

    op.create_table(
        "action_policy_audits",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("lead_id", sa.String(length=36), nullable=True),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("risk_level", sa.String(length=20), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("required_approval", sa.Boolean(), nullable=False),
        sa.Column("policy_version", sa.String(length=20), nullable=False),
        sa.Column("rules", sa.JSON(), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.Column("simulated", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["lead_id"], ["leads.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_action_policy_audits_action"), "action_policy_audits", ["action"], unique=False)
    op.create_index(op.f("ix_action_policy_audits_decision"), "action_policy_audits", ["decision"], unique=False)
    op.create_index(op.f("ix_action_policy_audits_lead_id"), "action_policy_audits", ["lead_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_action_policy_audits_lead_id"), table_name="action_policy_audits")
    op.drop_index(op.f("ix_action_policy_audits_decision"), table_name="action_policy_audits")
    op.drop_index(op.f("ix_action_policy_audits_action"), table_name="action_policy_audits")
    op.drop_table("action_policy_audits")

    op.drop_index(op.f("ix_identity_matches_status"), table_name="identity_matches")
    op.drop_index(op.f("ix_identity_matches_lead_b_id"), table_name="identity_matches")
    op.drop_index(op.f("ix_identity_matches_lead_a_id"), table_name="identity_matches")
    op.drop_table("identity_matches")

    op.drop_index(op.f("ix_lead_experiments_lead_id"), table_name="lead_experiments")
    op.drop_table("lead_experiments")

    op.drop_index(op.f("ix_lead_intelligence_events_lead_id"), table_name="lead_intelligence_events")
    op.drop_index(op.f("ix_lead_intelligence_events_event_type"), table_name="lead_intelligence_events")
    op.drop_table("lead_intelligence_events")
