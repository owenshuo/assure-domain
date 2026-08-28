from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID, uuid4

from assure_domain.domain.models import (
    AuditEvent,
    AuditEventType,
    DnsRecordSpec,
    DomainAvailability,
    DomainCandidate,
    DomainProvisioningPlan,
    ExternalDnsRecord,
    FactAuthority,
    PlanApproval,
    PlanEvidence,
    ProvisioningReceipt,
    TrustedFact,
    append_audit_event,
    canonical_sha256,
    utc_now,
)
from assure_domain.ports.namecom import NameComGateway


class WorkflowBlockedError(RuntimeError):
    pass


class WorkflowNotFoundError(LookupError):
    pass


class StaleApprovalError(RuntimeError):
    pass


@dataclass(frozen=True)
class DomainWorkflow:
    workflow_id: UUID
    plan: DomainProvisioningPlan
    facts: tuple[TrustedFact, ...] = ()
    candidates: tuple[DomainCandidate, ...] = ()
    approval: PlanApproval | None = None
    receipt: ProvisioningReceipt | None = None
    audit_events: tuple[AuditEvent, ...] = ()


REQUIRED_FACT_KEYS = (
    "domain.label",
    "domain.allowed_tlds",
    "service.owner",
    "service.environment",
    "endpoint.ipv4",
    "dns.ttl",
)


class AssureDomainService:
    def __init__(self, gateway: NameComGateway) -> None:
        self._gateway = gateway
        self._workflows: dict[UUID, DomainWorkflow] = {}

    async def create_plan(self, facts: tuple[TrustedFact, ...]) -> DomainWorkflow:
        effective = _effective_facts(facts)
        missing = tuple(key for key in REQUIRED_FACT_KEYS if key not in effective)
        if missing:
            raise WorkflowBlockedError(f"required_effective_facts_missing:{','.join(missing)}")
        values = {key: effective[key].value for key in REQUIRED_FACT_KEYS}
        _validate_values(values)

        candidates = await self._gateway.search_domains(
            label=str(values["domain.label"]),
            tlds=tuple(values["domain.allowed_tlds"]),
        )
        available = tuple(
            candidate
            for candidate in candidates
            if candidate.availability is DomainAvailability.AVAILABLE
            and not candidate.premium
            and candidate.purchase_type == "registration"
        )
        selected = min(
            available,
            key=lambda candidate: (
                candidate.purchase_price is None,
                candidate.purchase_price or 0,
                candidate.domain_name,
            ),
            default=None,
        )
        if selected is None:
            raise WorkflowBlockedError("no_available_domain_candidate")

        workflow_id = uuid4()
        created_at = utc_now()
        plan_fields: dict[str, Any] = {
            "workflow_id": workflow_id,
            "domain_name": selected.domain_name,
            "service_owner": values["service.owner"],
            "environment": values["service.environment"],
            "dns_records": (
                DnsRecordSpec(
                    host="@",
                    record_type="A",
                    answer=values["endpoint.ipv4"],
                    ttl=values["dns.ttl"],
                ),
            ),
            "evidence": tuple(
                PlanEvidence(
                    fact_key=key,
                    fact_version=effective[key].version,
                    assertion_ids=effective[key].assertion_ids,
                    source_refs=effective[key].source_refs,
                )
                for key in REQUIRED_FACT_KEYS
            ),
            "created_at": created_at,
        }
        unhashed_plan = DomainProvisioningPlan.model_construct(
            **plan_fields,
            plan_hash="0" * 64,
        )
        plan = DomainProvisioningPlan(
            **plan_fields,
            plan_hash=canonical_sha256(
                unhashed_plan.model_dump(mode="json", exclude={"plan_hash"})
            ),
        )
        events = append_audit_event(
            (),
            event_type=AuditEventType.PLAN_CREATED,
            payload={
                "workflow_id": str(workflow_id),
                "plan_hash": plan.plan_hash,
                "selected_domain": plan.domain_name,
                "candidate_count": len(candidates),
            },
        )
        workflow = DomainWorkflow(
            workflow_id=workflow_id,
            plan=plan,
            facts=facts,
            candidates=candidates,
            audit_events=events,
        )
        self._workflows[workflow_id] = workflow
        return workflow

    def approve_plan(
        self,
        *,
        workflow_id: UUID,
        plan_hash: str,
        approved_by: str,
    ) -> DomainWorkflow:
        workflow = self.get_workflow(workflow_id)
        if workflow.plan.plan_hash != plan_hash:
            raise StaleApprovalError("approval_plan_hash_mismatch")
        if workflow.receipt is not None:
            raise WorkflowBlockedError("workflow_already_executed")
        if workflow.approval is not None:
            if workflow.approval.approved_by == approved_by:
                return workflow
            raise WorkflowBlockedError("workflow_already_approved")
        approval = PlanApproval(
            approval_id=uuid4(),
            workflow_id=workflow_id,
            plan_hash=plan_hash,
            approved_by=approved_by,
            approved_at=utc_now(),
        )
        events = append_audit_event(
            workflow.audit_events,
            event_type=AuditEventType.PLAN_APPROVED,
            payload={
                "approval_id": str(approval.approval_id),
                "plan_hash": plan_hash,
                "approved_by": approved_by,
            },
        )
        updated = replace(workflow, approval=approval, audit_events=events)
        self._workflows[workflow_id] = updated
        return updated

    async def execute(self, *, workflow_id: UUID) -> DomainWorkflow:
        workflow = self.get_workflow(workflow_id)
        if workflow.receipt is not None:
            return workflow
        if workflow.approval is None:
            raise WorkflowBlockedError("human_approval_required")
        if workflow.approval.plan_hash != workflow.plan.plan_hash:
            raise StaleApprovalError("approved_plan_is_stale")

        events = append_audit_event(
            workflow.audit_events,
            event_type=AuditEventType.PROVISIONING_STARTED,
            payload={"plan_hash": workflow.plan.plan_hash},
        )
        domain = await self._gateway.register_domain(
            domain_name=workflow.plan.domain_name,
            idempotency_key=f"assuredomain:{workflow.plan.plan_hash}",
        )
        events = append_audit_event(
            events,
            event_type=AuditEventType.DOMAIN_REGISTERED,
            payload={"domain_name": domain.domain_name, "external_id": domain.external_id},
        )
        observed = await self._gateway.list_dns_records(domain_name=workflow.plan.domain_name)
        created_records = []
        for record in workflow.plan.dns_records:
            external = next(
                (item for item in observed if _dns_record_matches(item, record)),
                None,
            )
            if external is None:
                external = await self._gateway.create_dns_record(
                    domain_name=workflow.plan.domain_name,
                    record=record,
                )
            created_records.append(external)
            events = append_audit_event(
                events,
                event_type=AuditEventType.DNS_RECORD_CREATED,
                payload={"record_id": external.record_id, "type": external.record_type},
            )
        observed = await self._gateway.list_dns_records(domain_name=workflow.plan.domain_name)
        verified = all(record in observed for record in created_records)
        if not verified:
            raise WorkflowBlockedError("dns_write_verification_failed")
        receipt = ProvisioningReceipt(
            workflow_id=workflow_id,
            plan_hash=workflow.plan.plan_hash,
            domain=domain,
            dns_records=tuple(created_records),
            verified=True,
            completed_at=utc_now(),
        )
        events = append_audit_event(
            events,
            event_type=AuditEventType.PROVISIONING_VERIFIED,
            payload={"record_count": len(created_records), "verified": True},
        )
        updated = replace(workflow, receipt=receipt, audit_events=events)
        self._workflows[workflow_id] = updated
        return updated

    def get_workflow(self, workflow_id: UUID) -> DomainWorkflow:
        workflow = self._workflows.get(workflow_id)
        if workflow is None:
            raise WorkflowNotFoundError(str(workflow_id))
        return workflow

    def list_workflows(self) -> tuple[DomainWorkflow, ...]:
        return tuple(reversed(self._workflows.values()))


def _effective_facts(facts: tuple[TrustedFact, ...]) -> dict[str, TrustedFact]:
    effective: dict[str, TrustedFact] = {}
    for fact in facts:
        if fact.authority is not FactAuthority.EFFECTIVE:
            continue
        previous = effective.get(fact.fact_key)
        if previous is None or fact.version > previous.version:
            effective[fact.fact_key] = fact
    return effective


def _validate_values(values: dict[str, Any]) -> None:
    label = values["domain.label"]
    tlds = values["domain.allowed_tlds"]
    owner = values["service.owner"]
    environment = values["service.environment"]
    address = values["endpoint.ipv4"]
    ttl = values["dns.ttl"]
    if not isinstance(label, str) or not label or "." in label:
        raise WorkflowBlockedError("domain_label_invalid")
    if (
        not isinstance(tlds, list | tuple)
        or not tlds
        or not all(isinstance(item, str) and item.isalnum() for item in tlds)
    ):
        raise WorkflowBlockedError("allowed_tlds_invalid")
    if not isinstance(owner, str) or not owner.strip():
        raise WorkflowBlockedError("service_owner_invalid")
    if environment not in {"development", "staging", "production"}:
        raise WorkflowBlockedError("service_environment_invalid")
    if not isinstance(address, str) or len(address.split(".")) != 4:
        raise WorkflowBlockedError("endpoint_ipv4_invalid")
    if not isinstance(ttl, int) or isinstance(ttl, bool) or ttl < 300:
        raise WorkflowBlockedError("dns_ttl_invalid")


def _dns_record_matches(record: ExternalDnsRecord, expected: DnsRecordSpec) -> bool:
    return (
        _canonical_dns_host(record.host) == _canonical_dns_host(expected.host)
        and record.record_type == expected.record_type
        and record.answer == expected.answer
        and record.ttl == expected.ttl
    )


def _canonical_dns_host(host: str) -> str:
    return "@" if host in {"", "@"} else host
