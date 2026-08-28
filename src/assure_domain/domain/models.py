from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def utc_now() -> datetime:
    return datetime.now(UTC)


def canonical_sha256(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class FactAuthority(StrEnum):
    EFFECTIVE = "effective"
    CANDIDATE = "candidate"


class TrustedFact(FrozenModel):
    fact_key: str = Field(min_length=1)
    value: Any
    version: int = Field(ge=1)
    authority: FactAuthority
    assertion_ids: tuple[UUID, ...] = Field(min_length=1)
    source_refs: tuple[str, ...] = Field(min_length=1)


class DomainAvailability(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


class DomainCandidate(FrozenModel):
    domain_name: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]+[a-z0-9]$")
    availability: DomainAvailability
    purchase_price: float | None = Field(default=None, ge=0)
    renewal_price: float | None = Field(default=None, ge=0)
    premium: bool = False
    purchase_type: str = "registration"
    reason: str | None = None


class DnsRecordSpec(FrozenModel):
    host: str
    record_type: str = Field(pattern=r"^(A|AAAA|CNAME|MX|TXT)$")
    answer: str = Field(min_length=1)
    ttl: int = Field(ge=300)
    priority: int | None = Field(default=None, ge=0)


class PlanEvidence(FrozenModel):
    fact_key: str
    fact_version: int = Field(ge=1)
    assertion_ids: tuple[UUID, ...] = Field(min_length=1)
    source_refs: tuple[str, ...] = Field(min_length=1)


class DomainProvisioningPlan(FrozenModel):
    workflow_id: UUID
    domain_name: str
    service_owner: str
    environment: str
    dns_records: tuple[DnsRecordSpec, ...] = Field(min_length=1)
    evidence: tuple[PlanEvidence, ...] = Field(min_length=1)
    created_at: datetime
    plan_hash: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_hash(self) -> DomainProvisioningPlan:
        expected = canonical_sha256(self.model_dump(mode="json", exclude={"plan_hash"}))
        if self.plan_hash != expected:
            raise ValueError("plan_hash_mismatch")
        return self


class PlanApproval(FrozenModel):
    approval_id: UUID
    workflow_id: UUID
    plan_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    approved_by: str = Field(min_length=1)
    approved_at: datetime


class ExternalDomainReceipt(FrozenModel):
    domain_name: str
    external_id: str = Field(min_length=1)
    idempotency_key: str = Field(min_length=1)


class ExternalDnsRecord(FrozenModel):
    record_id: str = Field(min_length=1)
    domain_name: str
    host: str
    record_type: str
    answer: str
    ttl: int = Field(ge=300)


class ProvisioningReceipt(FrozenModel):
    workflow_id: UUID
    plan_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    domain: ExternalDomainReceipt
    dns_records: tuple[ExternalDnsRecord, ...] = Field(min_length=1)
    verified: bool
    completed_at: datetime


class AuditEventType(StrEnum):
    PLAN_CREATED = "plan_created"
    PLAN_APPROVED = "plan_approved"
    PROVISIONING_STARTED = "provisioning_started"
    DOMAIN_REGISTERED = "domain_registered"
    DNS_RECORD_CREATED = "dns_record_created"
    PROVISIONING_VERIFIED = "provisioning_verified"


class AuditEvent(FrozenModel):
    sequence: int = Field(ge=1)
    event_type: AuditEventType
    payload: dict[str, Any]
    previous_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    event_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    occurred_at: datetime


def append_audit_event(
    events: tuple[AuditEvent, ...],
    *,
    event_type: AuditEventType,
    payload: dict[str, Any],
    occurred_at: datetime | None = None,
) -> tuple[AuditEvent, ...]:
    timestamp = occurred_at or utc_now()
    sequence = len(events) + 1
    previous_hash = events[-1].event_hash if events else None
    body = {
        "sequence": sequence,
        "event_type": event_type.value,
        "payload": payload,
        "previous_hash": previous_hash,
        "occurred_at": timestamp.isoformat(),
    }
    event = AuditEvent(
        sequence=sequence,
        event_type=event_type,
        payload=payload,
        previous_hash=previous_hash,
        occurred_at=timestamp,
        event_hash=canonical_sha256(body),
    )
    return (*events, event)


def verify_audit_chain(events: tuple[AuditEvent, ...]) -> bool:
    rebuilt: tuple[AuditEvent, ...] = ()
    for event in events:
        rebuilt = append_audit_event(
            rebuilt,
            event_type=event.event_type,
            payload=event.payload,
            occurred_at=event.occurred_at,
        )
        if rebuilt[-1] != event:
            return False
    return True
