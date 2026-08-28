# Security policy

AssureDomain is fail-closed and Sandbox-only. The application rejects the production
name.com endpoint in both configuration validation and adapter construction.

## Runtime boundaries

- The default `fixture` mode performs no external operations.
- Sandbox discovery is read-only until `ASSUREDOMAIN_ALLOW_SANDBOX_WRITES=true`.
- Enabling Sandbox writes also requires a separate execution key of at least 16 characters.
- Every execution request must include the exact plan hash and a plan-specific confirmation
  phrase. The browser never stores the execution key.
- Premium domains and non-registration inventory are rejected.
- Domain create uses `X-Idempotency-Key`; ambiguous write failures are not blindly retried.
- DNS state is read before a create and read again after the write.

Never commit `.env`, API tokens, execution keys, contact data, or production credentials.
Report security issues privately to the repository owner rather than opening a public issue.
