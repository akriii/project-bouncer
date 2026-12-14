"""Request-scoped access to the tenant registry.

Tests (and demo deployments without ``DATABASE_URL``) attach only a Redis mock;
in that case a legacy Redis-backed repository is used so every router follows the
same service contract.
"""

from __future__ import annotations

from repositories.redis_backend import RedisTenantRepository
from services.tenant_service import TenantService


def get_tenant_service(request) -> TenantService:
    service = getattr(request.app.state, "tenant_service", None)
    redis = request.app.state.redis
    if service is None or getattr(service, "redis", None) is not redis:
        service = TenantService(redis, RedisTenantRepository(redis))
        request.app.state.tenant_service = service
    return service
