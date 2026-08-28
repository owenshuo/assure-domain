# AssureDomain

**One-line pitch:** Governed domain provisioning for AI agents — evidence in, human-approved
plan, verified name.com execution out.

**Demo video:** https://youtu.be/w73-dvYjq4M

**Source code:** https://github.com/owenshuo/assure-domain

## Inspiration

AI agents are increasingly able to launch services and modify infrastructure. Domain
registration is unusually risky in that flow: availability changes, purchases are not
casually reversible, premium inventory can be expensive, and an incorrect DNS write can
silently route production traffic to the wrong place. We wanted the speed of an agent without
letting a model guess its way through an irreversible operation.

## What it does

AssureDomain accepts versioned operational facts from a service catalog and deployment
system. It queries live name.com Sandbox inventory, selects a supported standard registration
candidate, and builds an immutable domain plus DNS plan. A human must approve the exact plan
hash. Only then can the system re-check availability, register the domain using an idempotency
key, create DNS, read the records back, and issue a verified receipt. Every transition is
recorded in a tamper-evident hash chain.

## How we built it

- FastAPI and Pydantic for the review API and strict contracts.
- A dependency-free responsive web console for the complete review workflow.
- A hexagonal name.com port with deterministic fixture and CORE v1 Sandbox adapters.
- Canonical SHA-256 plan binding and append-only audit-chain verification.
- Docker Compose and a non-root, read-only container for one-command startup.
- Pytest, Ruff, Mypy strict, and GitHub Actions quality gates.

## name.com API integration

The name.com API is functionally central. AssureDomain uses:

1. `POST /core/v1/domains:search` for registration inventory and pricing.
2. `POST /core/v1/domains:checkAvailability` immediately before execution.
3. `POST /core/v1/domains` with `X-Idempotency-Key` for safe registration.
4. `POST /core/v1/domains/{domainName}/records` for the approved DNS action.
5. `GET /core/v1/domains/{domainName}/records` for read-before-write protection and final
   verification.

## Challenges we ran into

The hardest part was not calling the API; it was defining where automation must stop. Search
is safe to automate, while registration and DNS require evidence, current availability,
policy checks, a human decision, idempotency, and verification. Sandbox credentials also have
an activation delay, so the adapter distinguishes authentication, rejection, rate-limit,
contract, and upstream failures rather than treating every non-200 response as retryable.

## Accomplishments we are proud of

- The browser demonstrates live name.com discovery without exposing credentials.
- Approval cannot be replayed against a changed plan.
- Premium and non-registration acquisitions fail closed.
- Production name.com URLs are rejected at two independent boundaries.
- The final screen proves DNS provider state and verifies the complete audit chain.

## What we learned

Agentic infrastructure needs more than tool access. It needs semantic authority, immutable
intent, explicit promotion and approval policies, idempotent external operations, and proof
that the requested state actually exists after the write.

## What's next

Persist workflows in PostgreSQL, add organization identity and role-based approvals, consume
service catalog events, add signed provider webhooks, and expose the governed operation as an
MCP tool that enterprise agents can safely call.

## Built with

Python, FastAPI, Pydantic, httpx, name.com CORE v1 Sandbox API, Docker, HTML, CSS, JavaScript,
Pytest, Ruff, Mypy, GitHub Actions.
