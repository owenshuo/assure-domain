from __future__ import annotations

import argparse
import asyncio
import json
import re

from assure_domain.adapters.namecom_core import NameComCoreGateway
from assure_domain.config import AssureDomainSettings

_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_TLD = re.compile(r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Search name.com Sandbox registration inventory without performing writes."
    )
    parser.add_argument(
        "label", help="Domain label, without a TLD (for example: assuredomain-demo)"
    )
    parser.add_argument(
        "--tld",
        action="append",
        dest="tlds",
        default=None,
        help="TLD to search; repeat for multiple TLDs (default: com, net, org)",
    )
    return parser.parse_args()


def _normalize(label: str, tlds: list[str] | None) -> tuple[str, tuple[str, ...]]:
    normalized_label = label.strip().lower()
    normalized_tlds = tuple(
        dict.fromkeys(tld.strip().lower().lstrip(".") for tld in (tlds or ["com", "net", "org"]))
    )
    if not _DNS_LABEL.fullmatch(normalized_label):
        raise SystemExit("label must be a single valid DNS label")
    if not normalized_tlds or len(normalized_tlds) > 50:
        raise SystemExit("provide between 1 and 50 TLDs")
    if any(not _TLD.fullmatch(tld) for tld in normalized_tlds):
        raise SystemExit("each TLD must be a valid ASCII TLD without a leading dot")
    return normalized_label, normalized_tlds


async def _main() -> None:
    args = _arguments()
    label, tlds = _normalize(args.label, args.tlds)
    settings = AssureDomainSettings()
    if settings.namecom_mode != "sandbox":
        raise SystemExit("Set ASSUREDOMAIN_NAMECOM_MODE=sandbox before live search.")

    async with NameComCoreGateway(
        base_url=settings.namecom_base_url,
        username=settings.namecom_username,
        token=settings.namecom_token.get_secret_value(),
    ) as gateway:
        candidates = await gateway.search_domains(label=label, tlds=tlds)

    print(
        json.dumps(
            {
                "environment": "name.com Sandbox",
                "operation": "search_only",
                "pricing_authority": "non_authoritative_test_data",
                "candidates": [candidate.model_dump(mode="json") for candidate in candidates],
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    asyncio.run(_main())
