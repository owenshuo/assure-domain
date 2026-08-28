from __future__ import annotations

from typing import Any, cast

import httpx

from assure_domain.domain.models import (
    DnsRecordSpec,
    DomainAvailability,
    DomainCandidate,
    ExternalDnsRecord,
    ExternalDomainReceipt,
)


class NameComApiError(RuntimeError):
    def __init__(self, code: str, *, status_code: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


class NameComAuthenticationError(NameComApiError):
    pass


class NameComRequestRejectedError(NameComApiError):
    pass


class NameComRateLimitError(NameComApiError):
    def __init__(self, *, retry_after: str | None) -> None:
        super().__init__("namecom_rate_limited", status_code=429)
        self.retry_after = retry_after


class NameComUpstreamError(NameComApiError):
    pass


class NameComContractError(NameComApiError):
    pass


class NameComCoreGateway:
    """Fail-closed adapter for name.com CORE v1 Sandbox."""

    def __init__(
        self,
        *,
        base_url: str,
        username: str,
        token: str,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        normalized = base_url.rstrip("/")
        if normalized != "https://api.dev.name.com":
            raise ValueError("namecom_core_gateway_requires_sandbox_endpoint")
        if not username.endswith("-test"):
            raise ValueError("namecom_core_gateway_requires_test_username")
        if not token:
            raise ValueError("namecom_core_gateway_requires_token")
        self._client = httpx.AsyncClient(
            base_url=normalized,
            auth=httpx.BasicAuth(username, token),
            headers={"Accept": "application/json"},
            timeout=timeout_seconds,
            transport=transport,
        )

    async def __aenter__(self) -> NameComCoreGateway:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def verify_connection(self) -> str:
        payload = await self._request("GET", "/core/v1/hello")
        server_name = payload.get("serverName")
        if not isinstance(server_name, str) or not server_name:
            raise NameComContractError("namecom_hello_contract_invalid")
        return server_name

    async def search_domains(
        self,
        *,
        label: str,
        tlds: tuple[str, ...],
    ) -> tuple[DomainCandidate, ...]:
        payload = await self._request(
            "POST",
            "/core/v1/domains:search",
            json={
                "keyword": label,
                "timeout": 2500,
                "tldFilter": list(tlds),
                "purchaseType": "registration",
            },
        )
        results = _object_list(payload, "results")
        candidates = tuple(_domain_candidate(item) for item in results)
        expected = {f"{label}.{tld}" for tld in tlds}
        exact = tuple(candidate for candidate in candidates if candidate.domain_name in expected)
        return tuple(sorted(exact, key=lambda item: item.domain_name))

    async def register_domain(
        self,
        *,
        domain_name: str,
        idempotency_key: str,
    ) -> ExternalDomainReceipt:
        availability = await self._request(
            "POST",
            "/core/v1/domains:checkAvailability",
            json={
                "domainNames": [domain_name],
                "purchaseType": "registration",
            },
        )
        results = _object_list(availability, "results")
        matches = [item for item in results if item.get("domainName") == domain_name]
        if len(matches) != 1:
            raise NameComContractError("namecom_availability_result_missing")
        result = matches[0]
        if result.get("purchasable") is not True:
            raise NameComRequestRejectedError("domain_no_longer_purchasable")
        if result.get("premium") is True:
            raise NameComRequestRejectedError("premium_domain_requires_explicit_price_policy")
        if result.get("purchaseType") != "registration":
            raise NameComRequestRejectedError("unsupported_domain_purchase_type")

        payload = await self._request(
            "POST",
            "/core/v1/domains",
            headers={"X-Idempotency-Key": idempotency_key},
            json={
                "domain": {
                    "domainName": domain_name,
                    "years": 1,
                    "autorenewEnabled": False,
                    "locked": True,
                    "privacyEnabled": True,
                }
            },
        )
        domain = _object(payload, "domain")
        returned_name = domain.get("domainName")
        if returned_name != domain_name:
            raise NameComContractError("namecom_create_domain_contract_invalid")
        order = payload.get("order")
        external_id = f"order:{order}" if isinstance(order, int | str) else f"domain:{domain_name}"
        return ExternalDomainReceipt(
            domain_name=domain_name,
            external_id=external_id,
            idempotency_key=idempotency_key,
        )

    async def create_dns_record(
        self,
        *,
        domain_name: str,
        record: DnsRecordSpec,
    ) -> ExternalDnsRecord:
        body: dict[str, Any] = {
            "host": record.host,
            "type": record.record_type,
            "answer": record.answer,
            "ttl": record.ttl,
        }
        if record.priority is not None:
            body["priority"] = record.priority
        payload = await self._request(
            "POST",
            f"/core/v1/domains/{domain_name}/records",
            json=body,
        )
        return _dns_record(payload, expected_domain=domain_name)

    async def list_dns_records(
        self,
        *,
        domain_name: str,
    ) -> tuple[ExternalDnsRecord, ...]:
        payload = await self._request(
            "GET",
            f"/core/v1/domains/{domain_name}/records",
        )
        records = _object_list(payload, "records")
        return tuple(_dns_record(item, expected_domain=domain_name) for item in records)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            response = await self._client.request(
                method,
                path,
                headers=headers,
                json=json,
            )
        except httpx.TimeoutException as exc:
            raise NameComUpstreamError("namecom_timeout") from exc
        except httpx.NetworkError as exc:
            raise NameComUpstreamError("namecom_network_error") from exc
        if response.status_code == 401:
            raise NameComAuthenticationError("namecom_authentication_failed", status_code=401)
        if response.status_code == 429:
            raise NameComRateLimitError(retry_after=response.headers.get("Retry-After"))
        if response.status_code in {400, 402, 403, 404, 409, 415, 422, 451}:
            raise NameComRequestRejectedError(
                f"namecom_request_rejected_{response.status_code}",
                status_code=response.status_code,
            )
        if response.status_code >= 500:
            raise NameComUpstreamError(
                f"namecom_upstream_{response.status_code}",
                status_code=response.status_code,
            )
        if response.status_code < 200 or response.status_code >= 300:
            raise NameComApiError(
                f"namecom_unexpected_status_{response.status_code}",
                status_code=response.status_code,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise NameComContractError("namecom_response_not_json") from exc
        if not isinstance(payload, dict):
            raise NameComContractError("namecom_response_not_object")
        return cast(dict[str, Any], payload)


def _object(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise NameComContractError(f"namecom_{key}_not_object")
    return cast(dict[str, Any], value)


def _object_list(payload: dict[str, Any], key: str) -> tuple[dict[str, Any], ...]:
    value = payload.get(key)
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise NameComContractError(f"namecom_{key}_not_object_list")
    return tuple(cast(dict[str, Any], item) for item in value)


def _domain_candidate(item: dict[str, Any]) -> DomainCandidate:
    domain_name = item.get("domainName")
    purchasable = item.get("purchasable")
    if not isinstance(domain_name, str) or not isinstance(purchasable, bool):
        raise NameComContractError("namecom_search_result_contract_invalid")
    return DomainCandidate(
        domain_name=domain_name,
        availability=(
            DomainAvailability.AVAILABLE if purchasable else DomainAvailability.UNAVAILABLE
        ),
        purchase_price=_optional_number(item.get("purchasePrice")),
        renewal_price=_optional_number(item.get("renewalPrice")),
        premium=item.get("premium") is True,
        purchase_type=str(item.get("purchaseType") or "unknown"),
        reason=str(item["reason"]) if item.get("reason") is not None else None,
    )


def _dns_record(item: dict[str, Any], *, expected_domain: str) -> ExternalDnsRecord:
    domain_name = item.get("domainName") or expected_domain
    record_id = item.get("id")
    host = item.get("host")
    record_type = item.get("type")
    answer = item.get("answer")
    ttl = item.get("ttl")
    if (
        domain_name != expected_domain
        or not isinstance(record_id, int | str)
        or not isinstance(host, str)
        or not isinstance(record_type, str)
        or not isinstance(answer, str)
        or not isinstance(ttl, int)
    ):
        raise NameComContractError("namecom_dns_record_contract_invalid")
    return ExternalDnsRecord(
        record_id=str(record_id),
        domain_name=domain_name,
        host=host,
        record_type=record_type,
        answer=answer,
        ttl=ttl,
    )


def _optional_number(value: object) -> float | None:
    if value is None:
        return None
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise NameComContractError("namecom_price_contract_invalid")
    return float(value)
