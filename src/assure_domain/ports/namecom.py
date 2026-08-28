from __future__ import annotations

from typing import Protocol

from assure_domain.domain.models import (
    DnsRecordSpec,
    DomainCandidate,
    ExternalDnsRecord,
    ExternalDomainReceipt,
)


class NameComGateway(Protocol):
    async def search_domains(
        self,
        *,
        label: str,
        tlds: tuple[str, ...],
    ) -> tuple[DomainCandidate, ...]: ...

    async def register_domain(
        self,
        *,
        domain_name: str,
        idempotency_key: str,
    ) -> ExternalDomainReceipt: ...

    async def create_dns_record(
        self,
        *,
        domain_name: str,
        record: DnsRecordSpec,
    ) -> ExternalDnsRecord: ...

    async def list_dns_records(
        self,
        *,
        domain_name: str,
    ) -> tuple[ExternalDnsRecord, ...]: ...
