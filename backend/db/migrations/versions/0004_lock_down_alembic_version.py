"""Lock down Alembic's version table against Supabase PostgREST exposure.

Revision ID: 0004_lock_down_alembic_version
Revises: 0003_registry_rls_lockdown
Create Date: 2026-12-30

Alembic creates ``alembic_version`` in the ``public`` schema by default.
Supabase publishes every table in ``public`` through PostgREST, so leaving this
table without RLS triggers a critical advisor finding. It only holds the current
revision ID, but it is an internal migration table and should never be exposed.

Enabling RLS with zero policies denies every row to roles that do not bypass
RLS. Bouncer connects as the table owner (or a role with ``BYPASSRLS``), and
Alembic itself owns the table, so migrations and application queries continue
to work. ``FORCE ROW LEVEL SECURITY`` is deliberately not set.
"""

from __future__ import annotations

from alembic import op

revision = "0004_lock_down_alembic_version"
down_revision = "0003_registry_rls_lockdown"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.alembic_version ENABLE ROW LEVEL SECURITY")
    op.execute(
        "COMMENT ON TABLE public.alembic_version IS "
        "'Alembic migration state; RLS enabled with zero policies (PostgREST must not read it)'"
    )

    # Defence in depth: Supabase grants ALL on public tables to anon/authenticated.
    op.execute(
        """
        DO $$
        DECLARE
            role_name text;
        BEGIN
            FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated']
            LOOP
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
                    EXECUTE format(
                        'REVOKE ALL ON TABLE public.alembic_version FROM %I', role_name
                    );
                END IF;
            END LOOP;
        END
        $$
        """
    )


def downgrade() -> None:
    # Grants are intentionally not restored: re-exposing the migration table to
    # Supabase's public API should be an explicit operator decision.
    op.execute("ALTER TABLE public.alembic_version DISABLE ROW LEVEL SECURITY")
