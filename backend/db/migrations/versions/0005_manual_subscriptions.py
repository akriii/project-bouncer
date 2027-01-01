"""Manual subscription billing tables (Step 5).

Revision ID: 0005_manual_subscriptions
Revises: 0004_lock_down_alembic_version
Create Date: 2026-12-31
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_manual_subscriptions"
down_revision = "0004_lock_down_alembic_version"
branch_labels = None
depends_on = None

_TABLES = ("billing_subscriptions", "billing_payments", "billing_events")


def upgrade() -> None:
    op.create_table(
        "billing_subscriptions",
        sa.Column("subscription_id", sa.String(length=64), primary_key=True),
        sa.Column("account_id", sa.String(length=128), nullable=False),
        sa.Column("account_email", sa.String(length=320), nullable=False, server_default=""),
        sa.Column("plan_id", sa.String(length=32), nullable=False),
        sa.Column(
            "client_id",
            sa.String(length=128),
            sa.ForeignKey("clients.client_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending_payment"),
        sa.Column("billing_cycle", sa.String(length=16), nullable=False, server_default="monthly"),
        sa.Column("amount_myr", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column(
            "amount_usd_estimate",
            sa.Numeric(precision=10, scale=2),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("grace_ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminder_3d_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminder_1d_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("grace_notice_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("suspension_notice_sent_at", sa.DateTime(timezone=True), nullable=True),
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
    op.create_index("ix_billing_subscriptions_account_id", "billing_subscriptions", ["account_id"])
    op.create_index("ix_billing_subscriptions_client_id", "billing_subscriptions", ["client_id"])

    op.create_table(
        "billing_payments",
        sa.Column("payment_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "subscription_id",
            sa.String(length=64),
            sa.ForeignKey("billing_subscriptions.subscription_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("account_id", sa.String(length=128), nullable=False),
        sa.Column(
            "client_id",
            sa.String(length=128),
            sa.ForeignKey("clients.client_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("plan_id", sa.String(length=32), nullable=False),
        sa.Column("amount_myr", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("method", sa.String(length=24), nullable=False),
        sa.Column("reference", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("proof_path", sa.String(length=512), nullable=False),
        sa.Column("proof_file_name", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("proof_content_type", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("proof_size", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending_review"),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("rejection_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_billing_payments_subscription_id", "billing_payments", ["subscription_id"])
    op.create_index("ix_billing_payments_account_id", "billing_payments", ["account_id"])
    op.create_index("ix_billing_payments_client_id", "billing_payments", ["client_id"])

    op.create_table(
        "billing_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "subscription_id",
            sa.String(length=64),
            sa.ForeignKey("billing_subscriptions.subscription_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("payment_id", sa.String(length=64), nullable=True),
        sa.Column(
            "at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.create_index("ix_billing_events_subscription_id", "billing_events", ["subscription_id"])

    # Same defence-in-depth lockdown as migrations 0003/0004: Supabase exposes
    # public tables through PostgREST, and these rows contain customer details
    # and proof references. Bouncer connects as owner and is unaffected by RLS.
    for table in _TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"COMMENT ON TABLE public.{table} IS "
            "'Bouncer manual subscription billing; RLS enabled with zero policies'"
        )
    op.execute(
        """
        DO $$
        DECLARE
            role_name text;
            table_name text;
        BEGIN
            FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated']
            LOOP
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
                    FOREACH table_name IN ARRAY ARRAY[
                        'billing_subscriptions', 'billing_payments', 'billing_events'
                    ]
                    LOOP
                        EXECUTE format(
                            'REVOKE ALL ON TABLE public.%I FROM %I', table_name, role_name
                        );
                    END LOOP;
                END IF;
            END LOOP;
        END
        $$
        """
    )


def downgrade() -> None:
    op.drop_index("ix_billing_events_subscription_id", table_name="billing_events")
    op.drop_table("billing_events")
    op.drop_index("ix_billing_payments_client_id", table_name="billing_payments")
    op.drop_index("ix_billing_payments_account_id", table_name="billing_payments")
    op.drop_index("ix_billing_payments_subscription_id", table_name="billing_payments")
    op.drop_table("billing_payments")
    op.drop_index("ix_billing_subscriptions_client_id", table_name="billing_subscriptions")
    op.drop_index("ix_billing_subscriptions_account_id", table_name="billing_subscriptions")
    op.drop_table("billing_subscriptions")
