from __future__ import annotations

from uuid import uuid4

import pytest

from assure_domain.adapters.fixture_namecom import FixtureNameComGateway
from assure_domain.application.service import (
    AssureDomainService,
    StaleApprovalError,
    WorkflowBlockedError,
    _dns_record_matches,
)
from assure_domain.domain.models import (
    DnsRecordSpec,
    ExternalDnsRecord,
    FactAuthority,
    TrustedFact,
    verify_audit_chain,
)


def _facts(*, candidate_label: bool = False) -> tuple[TrustedFact, ...]:
    values = {
        "domain.label": "atlas-control",
        "domain.allowed_tlds": ["com", "dev"],
        "service.owner": "Platform Operations",
        "service.environment": "staging",
        "endpoint.ipv4": "203.0.113.42",
        "dns.ttl": 300,
    }
    return tuple(
        TrustedFact(
            fact_key=key,
            value=value,
            version=1,
            authority=(
                FactAuthority.CANDIDATE
                if candidate_label and key == "domain.label"
                else FactAuthority.EFFECTIVE
            ),
            assertion_ids=(uuid4(),),
            source_refs=("service-catalog://atlas-control/v1",),
        )
        for key, value in values.items()
    )


async def test_full_flow_requires_approval_and_verifies_dns() -> None:
    gateway = FixtureNameComGateway(unavailable=frozenset({"atlas-control.com"}))
    service = AssureDomainService(gateway)

    workflow = await service.create_plan(_facts())
    assert workflow.plan.domain_name == "atlas-control.dev"
    assert [call[0] for call in gateway.calls] == ["search"]

    with pytest.raises(WorkflowBlockedError, match="human_approval_required"):
        await service.execute(workflow_id=workflow.workflow_id)
    assert [call[0] for call in gateway.calls] == ["search"]

    approved = service.approve_plan(
        workflow_id=workflow.workflow_id,
        plan_hash=workflow.plan.plan_hash,
        approved_by="reviewer@example.test",
    )
    completed = await service.execute(workflow_id=approved.workflow_id)

    assert completed.receipt is not None
    assert completed.receipt.verified is True
    assert [call[0] for call in gateway.calls] == [
        "search",
        "register",
        "list_dns",
        "create_dns",
        "list_dns",
    ]
    assert verify_audit_chain(completed.audit_events)


async def test_candidate_fact_cannot_authorize_a_domain_plan() -> None:
    service = AssureDomainService(FixtureNameComGateway())

    with pytest.raises(WorkflowBlockedError, match=r"domain\.label"):
        await service.create_plan(_facts(candidate_label=True))


async def test_approval_is_bound_to_exact_plan_hash() -> None:
    service = AssureDomainService(FixtureNameComGateway())
    workflow = await service.create_plan(_facts())

    with pytest.raises(StaleApprovalError, match="approval_plan_hash_mismatch"):
        service.approve_plan(
            workflow_id=workflow.workflow_id,
            plan_hash="0" * 64,
            approved_by="reviewer@example.test",
        )


async def test_execution_replay_is_idempotent() -> None:
    gateway = FixtureNameComGateway()
    service = AssureDomainService(gateway)
    workflow = await service.create_plan(_facts())
    service.approve_plan(
        workflow_id=workflow.workflow_id,
        plan_hash=workflow.plan.plan_hash,
        approved_by="reviewer@example.test",
    )

    first = await service.execute(workflow_id=workflow.workflow_id)
    second = await service.execute(workflow_id=workflow.workflow_id)

    assert second == first
    assert [call[0] for call in gateway.calls].count("register") == 1


def test_namecom_empty_apex_host_matches_at_sign_plan() -> None:
    observed = ExternalDnsRecord(
        record_id="provider-record-1",
        domain_name="assuredomain.test",
        host="",
        record_type="A",
        answer="203.0.113.42",
        ttl=300,
    )
    planned = DnsRecordSpec(
        host="@",
        record_type="A",
        answer="203.0.113.42",
        ttl=300,
    )

    assert _dns_record_matches(observed, planned)
