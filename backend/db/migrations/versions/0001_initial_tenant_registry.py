"""Initial durable tenant registry.

Revision ID: 0001_initial_tenant_registry
Revises:
Create Date: 2026-12-14
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial_tenant_registry"
down_revision = None
branch_labels = None
depends_on = None

TIER_CHECK = "tier IN ('tier1_queue', 'tier2_waf', 'tier3_lottery')"


def upgrade() -> None:
    op.create_table(
        "clients",
        sa.Column("client_id", sa.String(length=128), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("status IN ('active', 'suspended')", name="ck_clients_status"),
    )

    op.create_table(
        "client_tiers",
        sa.Column(
            "client_id",
            sa.String(length=128),
            sa.ForeignKey("clients.client_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("tier", sa.String(length=32), primary_key=True),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(TIER_CHECK, name="ck_client_tiers_tier"),
    )
    op.create_index("ix_client_tiers_tier", "client_tiers", ["tier"])

    op.create_table(
        "client_credentials",
        sa.Column(
            "client_id",
            sa.String(length=128),
            sa.ForeignKey("clients.client_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("secret_encrypted", sa.Text(), nullable=True),
        sa.Column("secret_prefix", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("previous_secret_encrypted", sa.Text(), nullable=True),
        sa.Column("previous_valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )

    op.create_table(
        "drops",
        sa.Column("drop_id", sa.String(length=128), primary_key=True),
        sa.Column(
            "client_id",
            sa.String(length=128),
            sa.ForeignKey("clients.client_id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("redirect_url", sa.String(length=2048), nullable=False, server_default=""),
        sa.Column("allowed_origins", sa.String(length=4096), nullable=False, server_default=""),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("auto_start", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "process_rate",
            sa.Numeric(precision=8, scale=2),
            nullable=False,
            server_default="20.0",
        ),
        sa.Column(
            "pre_auth_window_hours", sa.Integer(), nullable=False, server_default="48"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("client_id", sa.String(length=128), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("ip", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_audit_log_client_at", "audit_log", ["client_id", "at"])


def downgrade() -> None:
    op.drop_index("ix_audit_log_client_at", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("drops")
    op.drop_table("client_credentials")
    op.drop_index("ix_client_tiers_tier", table_name="client_tiers")
    op.drop_table("client_tiers")
    op.drop_table("clients")
