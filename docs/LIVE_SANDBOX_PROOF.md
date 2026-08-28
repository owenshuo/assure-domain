# Live name.com Sandbox proof

Validated on August 28, 2026 against `https://api.dev.name.com` using the guarded web flow.

| Evidence | Result |
|---|---|
| Domain | `assuredomain-proof-0828-wuzvu.com` |
| Plan hash | `15d3f133d1af7771a9e8e5948066eabe8bfc082934efad14c767f19a5b1df8cf` |
| Provider order | `2127539` |
| DNS intent | Apex A record → `203.0.113.42`, TTL 300 |
| Provider read-back | Host `""` (name.com apex representation), type `A`, answer `203.0.113.42`, TTL 300 |
| Audit chain | Six events, valid canonical hash chain |

The execution used live Sandbox Search, Check Availability, Create Domain, Create Record, and
List Records operations. Sandbox domains have no public DNS effect and incur no real charge.
Credentials and the ephemeral execution key are not stored in this document or repository.

The provider read-back also identified a real integration edge: name.com canonicalizes an
apex host submitted as `@` to an empty string. AssureDomain now treats both representations as
equivalent during replay protection and final verification.

## Recorded end-to-end competition proof

The final competition demo repeated the complete guarded path in a fresh Sandbox workflow.

| Evidence | Result |
|---|---|
| Domain | `assuredomain-demo-0828-eqmrbi.com` |
| Plan hash | `80af42d2c1194f346579215757243805499c8bb432eb347221dc35163fddb9a9` |
| Provider order | `2127577` |
| DNS intent | Apex A record → `203.0.113.42`, TTL 300 |
| Provider read-back | One matching DNS record verified |
| Audit chain | Six events, valid canonical hash chain |

This second run is the evidence shown in the final demo video. It used a temporary local-only
execution key, and the write-enabled runtime was stopped immediately after provider read-back.
