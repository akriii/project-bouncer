from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

CLIENT_ID_PATTERN = r"^[A-Za-z0-9_-]{3,64}$"
EVENT_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"


class LoginRequest(BaseModel):
    # ``student_id``/``password`` are the demo-only legacy path. Real shoppers
    # send a Supabase access token in the Authorization header instead.
    student_id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    password: Optional[str] = Field(default=None, min_length=1, max_length=256)
    client_id: Optional[str] = Field(default="default_client", min_length=1, max_length=128)


class JoinRequest(BaseModel):
    client_id: str = Field(default="default_client", min_length=1, max_length=128)
    return_to: Optional[str] = Field(default=None, max_length=2048)
    event_id: Optional[str] = Field(
        default=None,
        max_length=64,
        pattern=EVENT_ID_PATTERN,
        description="Tenant-scoped drop label. Defaults to the client's active drop.",
    )


class AdminLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


class ClientLoginRequest(BaseModel):
    client_id: str = Field(min_length=1, max_length=128)
    secret_key: str = Field(min_length=1, max_length=512)


class ClientConfigUpdateRequest(BaseModel):
    event_id: Optional[str] = Field(
        default=None,
        max_length=64,
        pattern=EVENT_ID_PATTERN,
        description="Which of the client's drops to update. Defaults to the active drop.",
    )
    redirect_url: Optional[str] = Field(default=None, max_length=2048)
    allowed_origins: Optional[str] = Field(default=None, max_length=4096)
    start_time: Optional[str] = Field(default=None, max_length=64)
    auto_start: Optional[bool] = None
    process_rate: Optional[float] = Field(
        default=None,
        gt=0,
        le=10_000,
        description="Clearance rate in users per second (must be positive).",
    )
    pre_auth_window_hours: Optional[int] = Field(
        None, ge=1, le=120, description="Pre-auth collection window in hours before drop start (1-120 hrs, max 5 days)"
    )

    @field_validator("redirect_url")
    @classmethod
    def validate_redirect_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return value
        from urllib.parse import urlparse

        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("redirect_url must be an absolute http(s) URL")
        return value

    @field_validator("allowed_origins")
    @classmethod
    def validate_allowed_origins(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        from core.origins import normalize_allowed_origins

        return normalize_allowed_origins(value)

    @field_validator("start_time")
    @classmethod
    def validate_start_time(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return value
        from core.time_utils import parse_start_time

        try:
            parse_start_time(value)
        except Exception as exc:
            raise ValueError("start_time must be an ISO-8601 timestamp or unix timestamp") from exc
        return value


class DropConfigPayload(BaseModel):
    redirect_url: str = Field(default="", max_length=2048)
    allowed_origins: str = Field(default="", max_length=4096)
    start_time: Optional[str] = Field(default=None, max_length=64)
    auto_start: bool = False
    process_rate: float = Field(default=20.0, gt=0, le=10_000)
    pre_auth_window_hours: int = Field(default=48, ge=1, le=120)

    @field_validator("redirect_url")
    @classmethod
    def validate_redirect_url(cls, value: str) -> str:
        if not value:
            return value
        from urllib.parse import urlparse

        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("redirect_url must be an absolute http(s) URL")
        return value

    @field_validator("allowed_origins")
    @classmethod
    def validate_allowed_origins(cls, value: str) -> str:
        from core.origins import normalize_allowed_origins

        return normalize_allowed_origins(value)

    @field_validator("start_time")
    @classmethod
    def validate_start_time(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return value
        from core.time_utils import parse_start_time

        try:
            parse_start_time(value)
        except Exception as exc:
            raise ValueError("start_time must be an ISO-8601 timestamp or unix timestamp") from exc
        return value


def _validate_tiers(value: list[str]) -> list[str]:
    from core.tiers import is_known_tier

    invalid = sorted({tier for tier in value if not is_known_tier(tier)})
    if invalid:
        raise ValueError(f"Unknown tier flags: {', '.join(invalid)}")
    return sorted(set(value))


class AdminClientCreateRequest(BaseModel):
    client_id: str = Field(min_length=3, max_length=64, pattern=CLIENT_ID_PATTERN)
    name: str = Field(default="", max_length=255)
    tiers: list[str] = Field(default_factory=list)
    secret_key: Optional[str] = Field(default=None, min_length=16, max_length=512)
    drop: DropConfigPayload = Field(default_factory=DropConfigPayload)

    @field_validator("tiers")
    @classmethod
    def validate_tiers(cls, value: list[str]) -> list[str]:
        return _validate_tiers(value)


class AdminClientUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=255)
    status: Optional[Literal["active", "suspended"]] = None


class TierUpdateRequest(BaseModel):
    tiers: list[str] = Field(default_factory=list)

    @field_validator("tiers")
    @classmethod
    def validate_tiers(cls, value: list[str]) -> list[str]:
        return _validate_tiers(value)


# ------------------------------------------------------------ Step 5 billing
class BillingClientDetails(BaseModel):
    organization_name: str = Field(min_length=2, max_length=120)
    client_id: str = Field(pattern=CLIENT_ID_PATTERN, min_length=3, max_length=64)
    contact_name: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=40)
    website: str = Field(default="", max_length=255)
    redirect_url: str = Field(default="", max_length=2048)
    allowed_origins: str = Field(default="", max_length=4096)
    start_time: Optional[str] = Field(default=None, max_length=64)
    auto_start: bool = False
    process_rate: float = Field(default=20.0, gt=0, le=10_000)
    pre_auth_window_hours: int = Field(default=48, ge=1, le=120)

    @field_validator("website")
    @classmethod
    def validate_website(cls, value: str) -> str:
        if not value:
            return value
        from urllib.parse import urlparse

        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("website must be an absolute http(s) URL")
        return value

    @field_validator("redirect_url")
    @classmethod
    def validate_redirect_url(cls, value: str) -> str:
        if not value:
            return value
        from urllib.parse import urlparse

        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("redirect_url must be an absolute http(s) URL")
        return value

    @field_validator("allowed_origins")
    @classmethod
    def validate_allowed_origins(cls, value: str) -> str:
        if not value:
            return ""
        from core.origins import normalize_allowed_origins

        return normalize_allowed_origins(value)

    @field_validator("start_time")
    @classmethod
    def validate_start_time(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return value
        from core.time_utils import parse_start_time

        try:
            parse_start_time(value)
        except Exception as exc:
            raise ValueError("start_time must be an ISO-8601 timestamp or unix timestamp") from exc
        return value


class BillingCheckoutRequest(BaseModel):
    plan_id: str = Field(min_length=1, max_length=32)
    details: BillingClientDetails


class AdminPaymentApproveRequest(BaseModel):
    notes: Optional[str] = Field(default=None, max_length=1000)


class AdminPaymentRejectRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=1000)


class AdminSubscriptionPlanRequest(BaseModel):
    plan_id: str = Field(min_length=1, max_length=32)


class AdminSubscriptionExtendRequest(BaseModel):
    days: int = Field(default=30, ge=1, le=365)
