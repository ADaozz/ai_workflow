"""initial workflow tables

Revision ID: 0001_initial
Revises:
Create Date: 2026-06-16
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workflows",
        sa.Column("workflow_id", sa.String(length=128), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("draft_version_id", sa.String(length=128), nullable=True),
        sa.Column("published_version_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.String(length=64), nullable=False),
    )
    op.create_table(
        "workflow_versions",
        sa.Column("version_id", sa.String(length=128), primary_key=True),
        sa.Column("workflow_id", sa.String(length=128), sa.ForeignKey("workflows.workflow_id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("workflow_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.String(length=64), nullable=False),
        sa.Column("published_at", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_workflow_versions_workflow_id", "workflow_versions", ["workflow_id"])
    op.create_table(
        "generation_history",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("workflow_id", sa.String(length=128), sa.ForeignKey("workflows.workflow_id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("changed_nodes_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("changed_edges_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.String(length=64), nullable=False),
    )
    op.create_index("ix_generation_history_workflow_id", "generation_history", ["workflow_id"])
    op.create_table(
        "workflow_runs",
        sa.Column("run_id", sa.String(length=128), primary_key=True),
        sa.Column("workflow_id", sa.String(length=128), sa.ForeignKey("workflows.workflow_id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("input_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("output_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.String(length=64), nullable=False),
        sa.Column("finished_at", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_workflow_runs_workflow_id", "workflow_runs", ["workflow_id"])
    op.create_table(
        "node_run_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(length=128), sa.ForeignKey("workflow_runs.run_id", ondelete="CASCADE"), nullable=False),
        sa.Column("node_id", sa.String(length=128), nullable=False),
        sa.Column("node_label", sa.String(length=255), nullable=False),
        sa.Column("node_kind", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("input_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("output_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.String(length=64), nullable=False),
        sa.Column("finished_at", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_node_run_logs_run_id", "node_run_logs", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_node_run_logs_run_id", table_name="node_run_logs")
    op.drop_table("node_run_logs")
    op.drop_index("ix_workflow_runs_workflow_id", table_name="workflow_runs")
    op.drop_table("workflow_runs")
    op.drop_index("ix_generation_history_workflow_id", table_name="generation_history")
    op.drop_table("generation_history")
    op.drop_index("ix_workflow_versions_workflow_id", table_name="workflow_versions")
    op.drop_table("workflow_versions")
    op.drop_table("workflows")
