from __future__ import annotations

import hmac
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from ipaddress import IPv4Address
from pathlib import Path
from typing import Any, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from assure_domain.adapters.fixture_namecom import FixtureNameComGateway
from assure_domain.adapters.namecom_core import NameComApiError, NameComCoreGateway
from assure_domain.application.service import (
    AssureDomainService,
    DomainWorkflow,
    StaleApprovalError,
    WorkflowBlockedError,
    WorkflowNotFoundError,
)
from assure_domain.config import AssureDomainSettings
from assure_domain.domain.models import (
    FactAuthority,
    TrustedFact,
    canonical_sha256,
    verify_audit_chain,
)
from assure_domain.ports.namecom import NameComGateway

STATIC_DIR = Path(__file__).with_name("static")
DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
TLD = re.compile(r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateWorkflowRequest(ApiModel):
    label: str
    tlds: tuple[str, ...] = Field(min_length=1, max_length=10)
    service_owner: str = Field(min_length=2, max_length=120)
    environment: Literal["development", "staging", "production"]
    endpoint_ipv4: IPv4Address
    dns_ttl: int = Field(ge=300, le=86400)
    service_catalog_ref: str = Field(min_length=8, max_length=240)
    deployment_ref: str = Field(min_length=8, max_length=240)
    facts_confirmed: bool

    @field_validator("label")
    @classmethod
    def validate_label(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not DNS_LABEL.fullmatch(normalized):
            raise ValueError("label_must_be_a_single_ascii_dns_label")
        return normalized

    @field_validator("tlds")
    @classmethod
    def validate_tlds(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        normalized = tuple(dict.fromkeys(item.strip().lower().lstrip(".") for item in value))
        if not normalized or any(not TLD.fullmatch(item) for item in normalized):
            raise ValueError("invalid_ascii_tld")
        return normalized


class ApprovalRequest(ApiModel):
    plan_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    approved_by: str = Field(min_length=2, max_length=120)


class ExecuteRequest(ApiModel):
    plan_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirmation: str
    execution_key: str = ""


def create_app(
    settings: AssureDomainSettings | None = None,
    gateway: NameComGateway | None = None,
) -> FastAPI:
    resolved_settings = settings or AssureDomainSettings()
    resolved_gateway = gateway or _gateway(resolved_settings)
    service = AssureDomainService(resolved_gateway)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        if isinstance(resolved_gateway, NameComCoreGateway):
            await resolved_gateway.aclose()

    app = FastAPI(
        title="AssureDomain",
        version="0.2.0",
        description="Governed domain provisioning for AI agents.",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.service = service
    app.mount("/assets", StaticFiles(directory=STATIC_DIR), name="assets")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "AssureDomain"}

    @app.get("/api/config")
    async def public_config() -> dict[str, Any]:
        sandbox = resolved_settings.namecom_mode == "sandbox"
        return {
            "mode": resolved_settings.namecom_mode,
            "provider": "name.com CORE v1" if sandbox else "deterministic fixture",
            "live_discovery": sandbox,
            "writes_enabled": (not sandbox) or resolved_settings.allow_sandbox_writes,
            "write_boundary": (
                "sandbox_only_with_execution_key" if sandbox else "simulated_fixture_only"
            ),
        }

    @app.get("/api/workflows")
    async def list_workflows() -> list[dict[str, Any]]:
        return [_workflow_payload(item, resolved_settings) for item in service.list_workflows()]

    @app.post("/api/workflows", status_code=201)
    async def create_workflow(request: CreateWorkflowRequest) -> dict[str, Any]:
        if not request.facts_confirmed:
            raise HTTPException(status_code=409, detail="effective_fact_confirmation_required")
        try:
            workflow = await service.create_plan(_trusted_facts(request))
        except WorkflowBlockedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except NameComApiError as exc:
            raise HTTPException(status_code=502, detail=exc.code) from exc
        return _workflow_payload(workflow, resolved_settings)

    @app.get("/api/workflows/{workflow_id}")
    async def get_workflow(workflow_id: UUID) -> dict[str, Any]:
        try:
            workflow = service.get_workflow(workflow_id)
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=404, detail="workflow_not_found") from exc
        return _workflow_payload(workflow, resolved_settings)

    @app.post("/api/workflows/{workflow_id}/approve")
    async def approve(workflow_id: UUID, request: ApprovalRequest) -> dict[str, Any]:
        try:
            workflow = service.approve_plan(
                workflow_id=workflow_id,
                plan_hash=request.plan_hash,
                approved_by=request.approved_by.strip(),
            )
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=404, detail="workflow_not_found") from exc
        except (StaleApprovalError, WorkflowBlockedError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _workflow_payload(workflow, resolved_settings)

    @app.post("/api/workflows/{workflow_id}/execute")
    async def execute(workflow_id: UUID, request: ExecuteRequest) -> dict[str, Any]:
        try:
            workflow = service.get_workflow(workflow_id)
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=404, detail="workflow_not_found") from exc
        if request.plan_hash != workflow.plan.plan_hash:
            raise HTTPException(status_code=409, detail="execution_plan_hash_mismatch")
        expected_confirmation = _confirmation_phrase(workflow.plan.plan_hash)
        if not hmac.compare_digest(request.confirmation, expected_confirmation):
            raise HTTPException(status_code=409, detail="execution_confirmation_mismatch")
        if resolved_settings.namecom_mode == "sandbox":
            if not resolved_settings.allow_sandbox_writes:
                raise HTTPException(status_code=403, detail="sandbox_writes_disabled")
            expected_key = resolved_settings.sandbox_execution_key.get_secret_value()
            if not hmac.compare_digest(request.execution_key, expected_key):
                raise HTTPException(status_code=403, detail="sandbox_execution_key_invalid")
        try:
            completed = await service.execute(workflow_id=workflow_id)
        except (StaleApprovalError, WorkflowBlockedError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except NameComApiError as exc:
            raise HTTPException(status_code=502, detail=exc.code) from exc
        return _workflow_payload(completed, resolved_settings)

    return app


def _gateway(settings: AssureDomainSettings) -> NameComGateway:
    if settings.namecom_mode == "fixture":
        return FixtureNameComGateway()
    return NameComCoreGateway(
        base_url=settings.namecom_base_url,
        username=settings.namecom_username,
        token=settings.namecom_token.get_secret_value(),
    )


def _trusted_facts(request: CreateWorkflowRequest) -> tuple[TrustedFact, ...]:
    values: tuple[tuple[str, Any, str], ...] = (
        ("domain.label", request.label, request.service_catalog_ref),
        ("domain.allowed_tlds", request.tlds, request.service_catalog_ref),
        ("service.owner", request.service_owner.strip(), request.service_catalog_ref),
        ("service.environment", request.environment, request.deployment_ref),
        ("endpoint.ipv4", str(request.endpoint_ipv4), request.deployment_ref),
        ("dns.ttl", request.dns_ttl, request.deployment_ref),
    )
    return tuple(
        TrustedFact(
            fact_key=key,
            value=value,
            version=1,
            authority=FactAuthority.EFFECTIVE,
            assertion_ids=(
                uuid5(NAMESPACE_URL, f"assuredomain:{source}:{key}:{canonical_sha256(value)}"),
            ),
            source_refs=(source,),
        )
        for key, value, source in values
    )


def _confirmation_phrase(plan_hash: str) -> str:
    return f"EXECUTE {plan_hash[:12]}"


def _workflow_payload(workflow: DomainWorkflow, settings: AssureDomainSettings) -> dict[str, Any]:
    if workflow.receipt is not None:
        status = "verified"
    elif workflow.approval is not None:
        status = "approved"
    else:
        status = "awaiting_approval"
    return {
        "workflow_id": str(workflow.workflow_id),
        "status": status,
        "provider_mode": settings.namecom_mode,
        "facts": [item.model_dump(mode="json") for item in workflow.facts],
        "candidates": [item.model_dump(mode="json") for item in workflow.candidates],
        "plan": workflow.plan.model_dump(mode="json"),
        "approval": workflow.approval.model_dump(mode="json") if workflow.approval else None,
        "receipt": workflow.receipt.model_dump(mode="json") if workflow.receipt else None,
        "audit_events": [item.model_dump(mode="json") for item in workflow.audit_events],
        "audit_chain_valid": verify_audit_chain(workflow.audit_events),
        "execution": {
            "writes_enabled": (settings.namecom_mode == "fixture" or settings.allow_sandbox_writes),
            "confirmation_phrase": _confirmation_phrase(workflow.plan.plan_hash),
            "requires_execution_key": settings.namecom_mode == "sandbox",
        },
    }


app = create_app()
