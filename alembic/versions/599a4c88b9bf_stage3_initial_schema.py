"""stage3_initial_schema

Revision ID: 599a4c88b9bf
Revises:
Create Date: 2026-07-29

Creates all Stage 3 PostgreSQL tables:
- revisions, tombstones, manifests, index_states, ingestions, chunks
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "599a4c88b9bf"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "revisions",
        sa.Column("revision_id", sa.String(64), primary_key=True),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("document_id", sa.String(64), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_index("ix_revisions_workspace_id", "revisions", ["workspace_id"])
    op.create_index("ix_revisions_document_id", "revisions", ["document_id"])
    op.create_index("ix_revisions_status", "revisions", ["status"])

    op.create_table(
        "tombstones",
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("revision_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verification_json", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("workspace_id", "revision_id"),
    )

    op.create_table(
        "manifests",
        sa.Column("index_version", sa.String(64), primary_key=True),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_index("ix_manifests_workspace_id", "manifests", ["workspace_id"])

    op.create_table(
        "index_states",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("index_version", sa.String(64), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_index_states_version", "index_states", ["index_version"])

    op.create_table(
        "ingestions",
        sa.Column("record_id", sa.String(64), primary_key=True),
        sa.Column("idempotency_key", sa.String(128), nullable=False, unique=True),
        sa.Column("payload_json", sa.Text(), nullable=False),
    )
    op.create_index("ix_ingestions_idempotency_key", "ingestions", ["idempotency_key"])

    op.create_table(
        "chunks",
        sa.Column("index_version", sa.String(64), nullable=False),
        sa.Column("chunk_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("document_id", sa.String(64), nullable=False),
        sa.Column("revision_id", sa.String(64), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("index_version", "chunk_id"),
    )
    op.create_index("ix_chunks_workspace_id", "chunks", ["workspace_id"])
    op.create_index("ix_chunks_revision_id", "chunks", ["revision_id"])


def downgrade() -> None:
    op.drop_table("chunks")
    op.drop_table("ingestions")
    op.drop_table("index_states")
    op.drop_table("manifests")
    op.drop_table("tombstones")
    op.drop_table("revisions")
