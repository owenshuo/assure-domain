from __future__ import annotations

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from assure_domain.adapters.namecom_core import (
    NameComAuthenticationError,
    NameComCoreGateway,
    NameComRateLimitError,
    NameComRequestRejectedError,
)
from assure_domain.config import AssureDomainSettings
from assure_domain.domain.models import DnsRecordSpec, DomainAvailability


def _gateway(handler: httpx.AsyncBaseTransport) -> NameComCoreGateway:
    return NameComCoreGateway(
        base_url="https://api.dev.name.com",
        username="assuredomain-test",
        token="test-token",
        transport=handler,
    )


async def test_core_gateway_executes_deep_sandbox_contract() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if path == "/core/v1/domains:search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "domainName": "atlas.dev",
                            "purchasable": True,
                            "premium": False,
                            "purchaseType": "registration",
                            "purchasePrice": 12.0,
                            "renewalPrice": 14.0,
                        }
                    ]
                },
            )
        if path == "/core/v1/domains:checkAvailability":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "domainName": "atlas.dev",
                            "purchasable": True,
                            "premium": False,
                            "purchaseType": "registration",
                        }
                    ]
                },
            )
        if path == "/core/v1/domains":
            return httpx.Response(200, json={"domain": {"domainName": "atlas.dev"}, "order": 7})
        if path == "/core/v1/domains/atlas.dev/records" and request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "id": 11,
                    "domainName": "atlas.dev",
                    "host": "@",
                    "type": "A",
                    "answer": "203.0.113.42",
                    "ttl": 300,
                },
            )
        if path == "/core/v1/domains/atlas.dev/records" and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "records": [
                        {
                            "id": 11,
                            "domainName": "atlas.dev",
                            "host": "@",
                            "type": "A",
                            "answer": "203.0.113.42",
                            "ttl": 300,
                        }
                    ]
                },
            )
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    async with _gateway(httpx.MockTransport(handler)) as gateway:
        candidates = await gateway.search_domains(label="atlas", tlds=("dev",))
        assert candidates[0].availability is DomainAvailability.AVAILABLE
        domain = await gateway.register_domain(
            domain_name="atlas.dev",
            idempotency_key="plan-hash",
        )
        record = await gateway.create_dns_record(
            domain_name="atlas.dev",
            record=DnsRecordSpec(
                host="@", record_type="A", answer="203.0.113.42", ttl=300
            ),
        )
        observed = await gateway.list_dns_records(domain_name="atlas.dev")

    assert domain.external_id == "order:7"
    assert record in observed
    assert requests[0].url.path == "/core/v1/domains:search"
    assert requests[2].headers["X-Idempotency-Key"] == "plan-hash"


@pytest.mark.parametrize("status", [400, 402, 403, 404, 409, 415, 422, 451])
async def test_core_gateway_classifies_rejected_requests(status: int) -> None:
    transport = httpx.MockTransport(lambda _request: httpx.Response(status, json={}))
    async with _gateway(transport) as gateway:
        with pytest.raises(NameComRequestRejectedError) as raised:
            await gateway.search_domains(label="atlas", tlds=("dev",))
    assert raised.value.status_code == status


async def test_core_gateway_classifies_authentication_failure() -> None:
    transport = httpx.MockTransport(lambda _request: httpx.Response(401, json={}))
    async with _gateway(transport) as gateway:
        with pytest.raises(NameComAuthenticationError):
            await gateway.verify_connection()


async def test_core_gateway_preserves_rate_limit_retry_after() -> None:
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(429, headers={"Retry-After": "10"}, json={})
    )
    async with _gateway(transport) as gateway:
        with pytest.raises(NameComRateLimitError) as raised:
            await gateway.verify_connection()
    assert raised.value.retry_after == "10"


def test_settings_refuse_production_endpoint_in_sandbox_mode() -> None:
    with pytest.raises(ValidationError, match="sandbox_mode_requires_namecom_test_endpoint"):
        AssureDomainSettings(
            namecom_mode="sandbox",
            namecom_base_url="https://api.name.com",
            namecom_username="assuredomain-test",
            namecom_token=SecretStr("test-token"),
        )
