"""Create the initial Command Center CRM schema.

Revision ID: 0001
Revises:
Create Date: 2026-08-29
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "prospects",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("external_attio_id", sa.Text(), nullable=True),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("normalized_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("company", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("firm_type", sa.Text(), server_default="Unknown", nullable=False),
        sa.Column("priority", sa.Text(), server_default="Unqualified", nullable=False),
        sa.Column("qualification_reason", sa.Text(), nullable=True),
        sa.Column("disqualification_reason", sa.Text(), nullable=True),
        sa.Column("stage", sa.Text(), server_default="No Stage", nullable=False),
        sa.Column("demo_scheduled_for", sa.Text(), nullable=True),
        sa.Column("demo_completed_at", sa.Text(), nullable=True),
        sa.Column("next_follow_up_due", sa.Text(), nullable=True),
        sa.Column("agreed_next_step", sa.Text(), nullable=True),
        sa.Column("unique_hook", sa.Text(), nullable=True),
        sa.Column("client_scenario", sa.Text(), nullable=True),
        sa.Column("objections", sa.Text(), nullable=True),
        sa.Column("file_requested", sa.Integer(), server_default="0", nullable=False),
        sa.Column("source", sa.Text(), server_default="manual", nullable=False),
        sa.Column("source_updated_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("external_attio_id"),
    )
    op.create_index(
        "prospects_email_unique",
        "prospects",
        [sa.text("lower(email)")],
        unique=True,
        postgresql_where=sa.text("email IS NOT NULL AND email != ''"),
        sqlite_where=sa.text("email IS NOT NULL AND email != ''"),
    )
    op.create_index("prospects_stage_idx", "prospects", ["stage"])
    op.create_index("prospects_followup_idx", "prospects", ["next_follow_up_due"])

    op.create_table(
        "meeting_notes",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("prospect_id", sa.Text(), nullable=False),
        sa.Column("external_granola_id", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("meeting_started_at", sa.Text(), nullable=True),
        sa.Column("web_url", sa.Text(), nullable=True),
        sa.Column("raw_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["prospect_id"], ["prospects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("external_granola_id"),
    )

    op.create_table(
        "sequence_templates",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("audience", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("active", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    op.create_table(
        "sequence_steps",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("sequence_id", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("delay_days", sa.Integer(), nullable=False),
        sa.Column("subject_template", sa.Text(), nullable=False),
        sa.Column("body_template", sa.Text(), nullable=False),
        sa.Column("requires_manual_review", sa.Integer(), server_default="1", nullable=False),
        sa.ForeignKeyConstraint(
            ["sequence_id"], ["sequence_templates.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sequence_id", "position"),
    )

    op.create_table(
        "enrollments",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("prospect_id", sa.Text(), nullable=False),
        sa.Column("sequence_id", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="draft", nullable=False),
        sa.Column("enrolled_at", sa.Text(), nullable=False),
        sa.Column("exited_at", sa.Text(), nullable=True),
        sa.Column("exit_reason", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["prospect_id"], ["prospects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sequence_id"], ["sequence_templates.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("enrollments_prospect_idx", "enrollments", ["prospect_id"])

    op.create_table(
        "followup_drafts",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("prospect_id", sa.Text(), nullable=False),
        sa.Column("enrollment_id", sa.Text(), nullable=False),
        sa.Column("step_position", sa.Integer(), nullable=False),
        sa.Column("scheduled_for", sa.Text(), nullable=False),
        sa.Column("to_email", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="pending_approval", nullable=False),
        sa.Column("gmail_draft_id", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["enrollment_id"], ["enrollments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["prospect_id"], ["prospects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("enrollment_id", "step_position"),
    )
    op.create_index(
        "followup_drafts_status_idx", "followup_drafts", ["status", "scheduled_for"]
    )

    op.create_table(
        "activities",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("prospect_id", sa.Text(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("actor_email", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["prospect_id"], ["prospects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "sync_runs",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("imported_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("skipped_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("actor_email", sa.Text(), nullable=True),
        sa.Column("started_at", sa.Text(), nullable=False),
        sa.Column("finished_at", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "settings",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )


def downgrade() -> None:
    op.drop_table("settings")
    op.drop_table("sync_runs")
    op.drop_table("activities")
    op.drop_index("followup_drafts_status_idx", table_name="followup_drafts")
    op.drop_table("followup_drafts")
    op.drop_index("enrollments_prospect_idx", table_name="enrollments")
    op.drop_table("enrollments")
    op.drop_table("sequence_steps")
    op.drop_table("sequence_templates")
    op.drop_table("meeting_notes")
    op.drop_index("prospects_followup_idx", table_name="prospects")
    op.drop_index("prospects_stage_idx", table_name="prospects")
    op.drop_index("prospects_email_unique", table_name="prospects")
    op.drop_table("prospects")
