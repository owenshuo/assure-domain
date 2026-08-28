# Architecture

AssureDomain is a small hexagonal application with one deliberate trust boundary: an AI
agent may propose a domain operation, but only effective facts and a human decision bound to
the exact immutable plan can authorize execution.

```mermaid
flowchart LR
    A[Service catalog evidence] --> F[Effective facts]
    B[Deployment evidence] --> F
    F --> P[Immutable provisioning plan]
    N[name.com Search] --> P
    P --> H{Human review\nexact plan hash}
    H -->|approved| C[name.com Check Availability]
    C --> R[name.com Register\nidempotency key]
    R --> D[name.com DNS Create]
    D --> V[name.com DNS Read-back]
    P --> L[Hash-chained audit ledger]
    H --> L
    R --> L
    D --> L
    V --> L
```

## Components

- `domain`: immutable facts, plans, approvals, receipts, and audit events.
- `application`: policy and orchestration without HTTP or vendor details.
- `ports`: the name.com capability contract.
- `adapters`: deterministic fixture and fail-closed name.com CORE v1 Sandbox adapter.
- `web`: FastAPI review API plus a dependency-free English review console.

## Invariants

1. Candidate facts never authorize a plan.
2. Plan content and evidence are protected by a canonical SHA-256 hash.
3. Approval of one hash cannot authorize a changed plan.
4. Production name.com endpoints cannot be configured.
5. Premium and non-registration inventory stop before create.
6. Registration re-checks availability and uses an idempotency key.
7. DNS execution is verified by provider read-back.
8. Every state transition extends a tamper-evident event chain.

The hackathon runtime is intentionally in-memory. A production deployment would persist the
same immutable models in PostgreSQL and dispatch external writes through a durable outbox.
