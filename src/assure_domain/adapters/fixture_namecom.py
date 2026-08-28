from __future__ import annotations

from collections import defaultdict

from assure_domain.domain.models import (
    DnsRecordSpec,
    DomainAvailability,
    DomainCandidate,
    ExternalDnsRecord,
    ExternalDomainReceipt,
)


class FixtureNameComGateway:
    """Deterministic name.com substitute used by tests and offline demos."""

    def __init__(self, *, unavailable: frozenset[str] = frozenset()) -> None:
        self._unavailable = unavailable
        self._domains: dict[str, ExternalDomainReceipt] = {}
        self._records: dict[str, list[ExternalDnsRecord]] = defaultdict(list)
        self.calls: list[tuple[str, str]] = []

    async def search_domains(
        self,
        *,
        label: str,
        tlds: tuple[str, ...],
    ) -> tuple[DomainCandidate, ...]:
        self.calls.append(("search", label))
        return tuple(
            DomainCandidate(
                domain_name=f"{label}.{tld}",
                availability=(
                    DomainAvailability.UNAVAILABLE
                    if f"{label}.{tld}" in self._unavailable
                    else DomainAvailability.AVAILABLE
                ),
                purchase_price=12.0 + index,
                renewal_price=14.0 + index,
            )
            for index, tld in enumerate(tlds)
        )

    async def register_domain(
        self,
        *,
        domain_name: str,
        idempotency_key: str,
    ) -> ExternalDomainReceipt:
        self.calls.append(("register", domain_name))
        existing = self._domains.get(domain_name)
        if existing is not None:
            if existing.idempotency_key != idempotency_key:
                raise RuntimeError("fixture_domain_already_registered")
            return existing
        receipt = ExternalDomainReceipt(
            domain_name=domain_name,
            external_id=f"fixture-domain:{domain_name}",
            idempotency_key=idempotency_key,
        )
        self._domains[domain_name] = receipt
        return receipt

    async def create_dns_record(
        self,
        *,
        domain_name: str,
        record: DnsRecordSpec,
    ) -> ExternalDnsRecord:
        if domain_name not in self._domains:
            raise RuntimeError("fixture_domain_not_registered")
        self.calls.append(("create_dns", domain_name))
        external = ExternalDnsRecord(
            record_id=f"fixture-record:{len(self._records[domain_name]) + 1}",
            domain_name=domain_name,
            host=record.host,
            record_type=record.record_type,
            answer=record.answer,
            ttl=record.ttl,
        )
        self._records[domain_name].append(external)
        return external

    async def list_dns_records(
        self,
        *,
        domain_name: str,
    ) -> tuple[ExternalDnsRecord, ...]:
        self.calls.append(("list_dns", domain_name))
        return tuple(self._records[domain_name])
