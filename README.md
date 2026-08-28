# AssureDomain

**Governed domain provisioning for AI agents.**

AssureDomain turns trusted operational facts into a reviewable domain and DNS plan. It
uses the name.com API for discovery, registration, and DNS management, but refuses to
perform a write until a human approval is bound to the exact immutable plan hash.

## Trust boundary

1. Every required input must be a promoted, versioned fact with evidence references.
2. Domain discovery may run automatically.
3. Registration and DNS writes require an approval for the exact plan hash.
4. Execution uses an idempotency key and reads DNS records back after the write.
5. Every transition is recorded in a tamper-evident hash chain.

The project supports a deterministic fixture and a fail-closed name.com CORE v1 Sandbox
adapter. Production name.com endpoints are deliberately rejected by configuration and by
the adapter constructor.

## Development

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

## name.com Sandbox

Create a Development/Test Environment token in name.com account settings, then copy the
local configuration template:

```powershell
Copy-Item .env.example .env
```

Set `ASSUREDOMAIN_NAMECOM_MODE=sandbox`, use the Sandbox username ending in `-test`, and
store the Development/Test token only in the ignored `.env` file. Verify the credentials
without performing any domain or DNS writes:

```powershell
.venv\Scripts\python scripts\verify_namecom_sandbox.py
```

Run a real Sandbox discovery request without registering a domain or changing DNS:

```powershell
.venv\Scripts\python scripts\search_namecom_sandbox.py assuredomain-demo --tld com --tld net
```

The command is intentionally search-only. Its prices and availability are Sandbox test
data and must not be promoted as production facts.

The live adapter implements the challenge's central API path:

- `POST /core/v1/domains:search`
- `POST /core/v1/domains:checkAvailability`
- `POST /core/v1/domains` with `X-Idempotency-Key`
- `POST /core/v1/domains/{domainName}/records`
- `GET /core/v1/domains/{domainName}/records`

It rejects premium or non-registration acquisitions until an explicit pricing policy is
implemented. It does not retry ambiguous write failures automatically.
