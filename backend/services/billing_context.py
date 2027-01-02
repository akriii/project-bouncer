"""Request-scoped access to the billing service.

Real deployments construct ``app.state.billing_service`` during startup (with
Postgres + Supabase Storage + Resend). Tests and demo apps that only attach a
Redis mock get an in-memory billing service so every router follows the same
contract.
"""

from __future__ import annotations

from db import session as db_session
from repositories.billing_memory import InMemoryBillingRepository
from repositories.billing_postgres import PostgresBillingRepository
from services.billing import BillingService
from services.email import ResendEmailSender
from services.payment_storage import build_proof_storage
from services.tenant_context import get_tenant_service


def build_billing_service(tenant_service) -> BillingService:
    if db_session._engine is not None:
        repository = PostgresBillingRepository(db_session.session_factory())
    else:
        repository = InMemoryBillingRepository()
    return BillingService(
        repository,
        tenant_service,
        storage=build_proof_storage(),
        email_sender=ResendEmailSender(),
    )


def get_billing_service(request) -> BillingService:
    service = getattr(request.app.state, "billing_service", None)
    if service is None:
        service = build_billing_service(get_tenant_service(request))
        request.app.state.billing_service = service
    return service
