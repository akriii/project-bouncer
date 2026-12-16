"""Lock down the registry schema against Supabase PostgREST exposure.

Revision ID: 0003_registry_rls_lockdown
Revises: 0002_event_namespacing
Create Date: 2026-12-15

Supabase publishes every table in the ``public`` schema through PostgREST, which
is reachable with the project's public ``anon`` key. The tenant registry holds
encrypted signing secrets, tier entitlements and the audit trail, so it must
never be readable (or writable) through that API.

Enabling row-level security with **zero policies** denies every row to any role
that does not bypass RLS. Bouncer connects as the table owner (or a role with
``BYPASSRLS``), so application queries are unaffected. ``FORCE ROW LEVEL
SECURITY`` is deliberately *not* set: it would also apply RLS to the owner and
break the backend.
"""

from __future__ import annotations

from alembic import op

revision = "0003_registry_rls_lockdown"
down_revision = "0002_event_namespacing"
branch_labels = None
depends_on = None

_TABLES = ("clients", "client_tiers", "client_credentials", "drops", "audit_log")


def upgrade() -> None:
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"COMMENT ON TABLE {table} IS "
            f"'Bouncer tenant registry; RLS enabled with zero policies (PostgREST must not read it)'"
        )

    # Supabase grants ALL on public tables to the anon/authenticated roles. RLS
    # already blocks row access, but removing the table privilege is defence in
    # depth (and stops schema introspection from revealing column names).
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
                        'clients', 'client_tiers', 'client_credentials', 'drops', 'audit_log'
                    ]
                    LOOP
                        EXECUTE format(
                            'REVOKE ALL ON TABLE %I FROM %I', table_name, role_name
                        );
                    END LOOP;
                END IF;
            END LOOP;
        END
        $$
        """
    )


def downgrade() -> None:
    # Grants are intentionally not restored: re-exposing the registry to
    # Supabase's public API should be an explicit operator decision.
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
