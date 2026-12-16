"""Event namespacing for drops plus per-tenant JWT revocation.

Revision ID: 0002_event_namespacing
Revises: 0001_initial_tenant_registry
Create Date: 2026-12-15
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_event_namespacing"
down_revision = "0001_initial_tenant_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. A client can have many drops over time, not exactly one.
    op.drop_constraint("drops_client_id_key", "drops", type_="unique")

    # 2. Every drop gets a tenant-scoped event label.
    op.add_column(
        "drops",
        sa.Column("event_id", sa.String(length=64), nullable=False, server_default="default"),
    )
    op.create_unique_constraint(
        "uq_drops_client_event", "drops", ["client_id", "event_id"]
    )

    # ``drop_id`` was historically equal to ``client_id``. Keep existing values
    # (the column is only a display/routing handle) but widen it for synthetic
    # ``{client_id}:{event_id}`` ids and allow new rows.
    op.alter_column(
        "drops",
        "drop_id",
        existing_type=sa.String(length=128),
        type_=sa.String(length=160),
        existing_nullable=False,
    )

    # 3. Per-tenant dashboard JWT revocation counter (Step 1.8c).
    op.add_column(
        "client_credentials",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="1"),
    )


def downgrade() -> None:
    op.drop_column("client_credentials", "token_version")
    op.alter_column(
        "drops",
        "drop_id",
        existing_type=sa.String(length=160),
        type_=sa.String(length=128),
        existing_nullable=False,
    )
    op.drop_constraint("uq_drops_client_event", "drops", type_="unique")
    op.drop_column("drops", "event_id")
    op.create_unique_constraint("drops_client_id_key", "drops", ["client_id"])
