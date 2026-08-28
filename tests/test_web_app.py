from __future__ import annotations

from typing import Any, cast

from fastapi.testclient import TestClient
from pydantic import SecretStr

from assure_domain.adapters.fixture_namecom import FixtureNameComGateway
from assure_domain.config import AssureDomainSettings
from assure_domain.web.app import create_app


def _request() -> dict[str, Any]:
    return {
        "label": "assuredomain-web",
        "tlds": ["com", "net", "org"],
        "service_owner": "Platform Engineering",
        "environment": "staging",
        "endpoint_ipv4": "203.0.113.42",
        "dns_ttl": 300,
        "service_catalog_ref": "service-catalog://launch/assuredomain-web-v1",
        "deployment_ref": "deployment://staging/release-2026.08.28",
        "facts_confirmed": True,
    }


def _json(response: Any) -> dict[str, Any]:
    return cast(dict[str, Any], response.json())


def test_fixture_console_completes_governed_flow() -> None:
    gateway = FixtureNameComGateway()
    app = create_app(AssureDomainSettings(namecom_mode="fixture"), gateway)

    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/assets/app.js").status_code == 200
        config = _json(client.get("/api/config"))
        assert config["mode"] == "fixture"

        created_response = client.post("/api/workflows", json=_request())
        assert created_response.status_code == 201
        created = _json(created_response)
        workflow_id = created["workflow_id"]
        plan_hash = created["plan"]["plan_hash"]
        assert created["status"] == "awaiting_approval"
        assert created["audit_chain_valid"] is True
        assert len(created["candidates"]) == 3

        blocked = client.post(
            f"/api/workflows/{workflow_id}/execute",
            json={
                "plan_hash": plan_hash,
                "confirmation": f"EXECUTE {plan_hash[:12]}",
            },
        )
        assert blocked.status_code == 409
        assert _json(blocked)["detail"] == "human_approval_required"

        stale = client.post(
            f"/api/workflows/{workflow_id}/approve",
            json={"plan_hash": "0" * 64, "approved_by": "reviewer@assuredomain.dev"},
        )
        assert stale.status_code == 409

        approved_response = client.post(
            f"/api/workflows/{workflow_id}/approve",
            json={"plan_hash": plan_hash, "approved_by": "reviewer@assuredomain.dev"},
        )
        assert approved_response.status_code == 200
        assert _json(approved_response)["status"] == "approved"

        wrong_phrase = client.post(
            f"/api/workflows/{workflow_id}/execute",
            json={"plan_hash": plan_hash, "confirmation": "EXECUTE something-else"},
        )
        assert wrong_phrase.status_code == 409

        completed_response = client.post(
            f"/api/workflows/{workflow_id}/execute",
            json={
                "plan_hash": plan_hash,
                "confirmation": f"EXECUTE {plan_hash[:12]}",
            },
        )
        assert completed_response.status_code == 200
        completed = _json(completed_response)
        assert completed["status"] == "verified"
        assert completed["receipt"]["verified"] is True
        assert completed["audit_chain_valid"] is True


def test_sandbox_console_refuses_writes_when_server_policy_is_disabled() -> None:
    settings = AssureDomainSettings(
        namecom_mode="sandbox",
        namecom_base_url="https://api.dev.name.com",
        namecom_username="assuredomain-test",
        namecom_token=SecretStr("test-token"),
        allow_sandbox_writes=False,
    )
    app = create_app(settings, FixtureNameComGateway())

    with TestClient(app) as client:
        created = _json(client.post("/api/workflows", json=_request()))
        workflow_id = created["workflow_id"]
        plan_hash = created["plan"]["plan_hash"]
        client.post(
            f"/api/workflows/{workflow_id}/approve",
            json={"plan_hash": plan_hash, "approved_by": "reviewer@assuredomain.dev"},
        )
        blocked = client.post(
            f"/api/workflows/{workflow_id}/execute",
            json={
                "plan_hash": plan_hash,
                "confirmation": f"EXECUTE {plan_hash[:12]}",
                "execution_key": "not-used",
            },
        )
        assert blocked.status_code == 403
        assert _json(blocked)["detail"] == "sandbox_writes_disabled"
