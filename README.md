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

The first vertical slice uses a deterministic name.com fixture. Sandbox CORE API
integration, persistence, API/UI, and the public demo are added in subsequent slices.

## Development

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```
