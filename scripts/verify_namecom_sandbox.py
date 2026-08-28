from __future__ import annotations

import asyncio

from assure_domain.adapters.namecom_core import NameComCoreGateway
from assure_domain.config import AssureDomainSettings


async def _main() -> None:
    settings = AssureDomainSettings()
    if settings.namecom_mode != "sandbox":
        raise SystemExit("Set ASSUREDOMAIN_NAMECOM_MODE=sandbox before live verification.")
    async with NameComCoreGateway(
        base_url=settings.namecom_base_url,
        username=settings.namecom_username,
        token=settings.namecom_token.get_secret_value(),
    ) as gateway:
        server_name = await gateway.verify_connection()
    print(f"name.com Sandbox verified: {server_name}")


if __name__ == "__main__":
    asyncio.run(_main())
