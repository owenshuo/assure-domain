# AssureDomain

[![quality-gate](https://github.com/owenshuo/assure-domain/actions/workflows/ci.yml/badge.svg)](https://github.com/owenshuo/assure-domain/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-Apache--2.0-6cce91.svg)](LICENSE)

> **Governed domain provisioning for AI agents — evidence in, human-approved plan, verified
> name.com execution out.**

AssureDomain is not a domain search wrapper. It is a trust boundary for agentic
infrastructure: versioned facts become an immutable domain and DNS plan, a human approves the
exact plan hash, and name.com executes the operation with idempotency and read-back proof.

Built for the **name.com Domain API Challenge** at the DevNetwork API + Cloud + AI Hackathon
2026.

## What the demo proves

- Live name.com CORE v1 Sandbox discovery and registration pricing.
- Six effective facts tied to human-readable evidence references.
- Automatic rejection of candidate facts, premium domains, and non-registration inventory.
- A canonical SHA-256 plan hash that binds values, evidence versions, and DNS intent.
- Human approval that cannot authorize a stale or changed plan.
- Pre-registration availability re-check and `X-Idempotency-Key` protection.
- DNS read-before-write and post-write provider verification.
- A tamper-evident audit chain and verified provisioning receipt.

## One-command demo

The default mode is a deterministic fixture that performs the complete experience without
credentials or network access:

```bash
docker compose up --build
```

Open <http://localhost:8000>.

Local Python startup is also supported:

```powershell
.\scripts\run_demo.ps1
```

```bash
./scripts/run_demo.sh
```

## Live name.com Sandbox discovery

Copy `.env.example` to `.env`, then use the **Development/Test Environment** username and
token from name.com:

```dotenv
ASSUREDOMAIN_NAMECOM_MODE=sandbox
ASSUREDOMAIN_NAMECOM_BASE_URL=https://api.dev.name.com
ASSUREDOMAIN_NAMECOM_USERNAME=your-username-test
ASSUREDOMAIN_NAMECOM_TOKEN=your-test-token
ASSUREDOMAIN_ALLOW_SANDBOX_WRITES=false
```

The UI now performs live Search, but registration and DNS remain disabled. Verify the
connection or run a search directly:

```powershell
.venv\Scripts\python scripts\verify_namecom_sandbox.py
.venv\Scripts\python scripts\search_namecom_sandbox.py assuredomain-demo --tld com --tld net
```

Sandbox prices and availability are test data and must not be promoted as production facts.

## Controlled Sandbox writes

Sandbox writes require all of the following:

1. `ASSUREDOMAIN_ALLOW_SANDBOX_WRITES=true`.
2. `ASSUREDOMAIN_SANDBOX_EXECUTION_KEY` with at least 16 characters.
3. Effective source facts.
4. A human approval for the exact plan hash.
5. The plan-specific `EXECUTE <hash-prefix>` confirmation phrase.

Production name.com endpoints are rejected in configuration and adapter construction.

## Architecture

```mermaid
flowchart LR
    E[Versioned evidence] --> F[Effective facts]
    F --> P[Immutable plan + SHA-256]
    S[name.com Search] --> P
    P --> H{Human approval}
    H --> C[name.com availability re-check]
    C --> R[Idempotent registration]
    R --> D[DNS create]
    D --> V[DNS read-back verification]
    P & H & R & D & V --> A[Hash-chained audit ledger]
```

See [Architecture](docs/ARCHITECTURE.md), [Security](SECURITY.md), and the
[judging-criteria map](docs/JUDGING_MAP.md).

## API depth

| Stage | name.com CORE v1 operation | Why it is required |
|---|---|---|
| Discover | `POST /core/v1/domains:search` | Exact registration inventory and test pricing |
| Re-check | `POST /core/v1/domains:checkAvailability` | Prevent stale purchases |
| Register | `POST /core/v1/domains` | Idempotent approved domain creation |
| Configure | `POST /core/v1/domains/{domain}/records` | Apply approved DNS intent |
| Verify | `GET /core/v1/domains/{domain}/records` | Prove provider state after execution |

## Quality gates

```bash
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m mypy --strict src tests scripts
docker build -t assuredomain .
```

## Demo and submission assets

- [Public 99-second demo video](https://youtu.be/w73-dvYjq4M)
- [2–4 minute demo script](docs/DEMO_SCRIPT.md)
- [Devpost submission draft](docs/DEVPOST_SUBMISSION.md)
- [Judging map](docs/JUDGING_MAP.md)
- [Live name.com Sandbox proof](docs/LIVE_SANDBOX_PROOF.md)

## License

Apache-2.0
