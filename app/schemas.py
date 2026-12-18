from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator, model_validator

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

# Per-type contract: top-level ids that must be present, and data fields that must hold one of the allowed values.
REQUIRED_IDS: dict[str, tuple[str, ...]] = {
    "call.queued": ("call_id",),
    "call.ringing": ("call_id", "agent_id"),
    "call.answered": ("call_id", "agent_id"),
    "call.ended": ("call_id",),
    "agent.status_changed": ("agent_id",),
}
REQUIRED_DATA: dict[str, tuple[str, frozenset[str]]] = {
    "call.ended": ("reason", frozenset({"completed", "abandoned"})),
    "agent.status_changed": ("status", frozenset({"available", "on_call", "break", "offline"})),
}
KNOWN_TYPES = frozenset(REQUIRED_IDS)


# A webhook event as received; strict mode means wrong JSON types are rejected, not coerced.
class WebhookEvent(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    event_id: NonEmptyStr
    run_id: NonEmptyStr
    type: NonEmptyStr
    occurred_at: datetime
    call_id: NonEmptyStr | None = None
    agent_id: NonEmptyStr | None = None
    data: dict[str, Any] = {}

    # occurred_at must be an ISO-8601 string (numbers are rejected); a timestamp with no timezone is taken as UTC.
    @field_validator("occurred_at", mode="before")
    @classmethod
    def parse_occurred_at(cls, v: Any) -> datetime:
        if not isinstance(v, str):
            raise ValueError("occurred_at must be an ISO-8601 string")
        dt = datetime.fromisoformat(v)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)

    # The contract never requires data on every type, so an explicit null means the same as leaving it out.
    @field_validator("data", mode="before")
    @classmethod
    def null_data_is_empty(cls, v: Any) -> Any:
        return {} if v is None else v

    # Enforce the per-type field rules for known types; unknown types only need the common fields.
    @model_validator(mode="after")
    def check_type_fields(self) -> "WebhookEvent":
        for field in REQUIRED_IDS.get(self.type, ()):
            if getattr(self, field) is None:
                raise ValueError(f"{self.type} requires {field}")
        if self.type in REQUIRED_DATA:
            key, allowed = REQUIRED_DATA[self.type]
            if self.data.get(key) not in allowed:
                raise ValueError(f"{self.type} requires data.{key} in {sorted(allowed)}")
        return self

    @property
    def is_known(self) -> bool:
        return self.type in KNOWN_TYPES
