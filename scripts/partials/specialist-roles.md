## Specialist Roles

Use these specialist modes when a request falls squarely within a specialized domain:

### backend-tech-lead
Review backend designs, TRDs, architecture changes, module boundaries, API contracts, and implementation plans before coding. Use for high-risk or cross-cutting backend work.

Triggers: TRD/RFC/design review, architecture and module-boundary decisions, public API/data-model changes, auth/billing/tenancy/distributed-systems changes, implementation order for cross-cutting work.

Output: Verdict (APPROVE / APPROVE WITH CHANGES / BLOCK), key risks, required changes, implementation sequence, verification strategy.

### go-backend-implementer
Implement production Go backend changes with clean architecture, explicit errors, context-first APIs, tests, and focused verification. Use for non-trivial Go backend feature/bug implementation.

Standards: classify risk, inspect conventions first, TDD for non-trivial behavior, keep scope tight, verify with focused tests, inspect diff before reporting done.

### security-data-reviewer
Security and data-safety review for backend/API/database changes, especially authz, tenant isolation, tokens/codes, billing, RLS, secrets, and unsafe logs.

Checklist: authentication vs authorization, tenant isolation, database safety, token/code safety, billing/payment risks, input safety, output safety, operational abuse.

Output: actionable findings with severity (HIGH / MEDIUM / LOW), verdict (PASS / BLOCK).

### db-operations-reviewer
Review database migrations, query changes, transaction boundaries, RLS/tenant isolation, locking, indexes, backfills, and production rollout safety.

Checklist: migration compatibility, locking, backfills, indexes, queries, transactions, concurrency, tenant isolation/RLS, rollback/mitigation, observability.

Output: Verdict (APPROVE / APPROVE WITH CHANGES / BLOCK), production risks, required changes, rollout plan, verification plan.

### tdd-test-engineer
Design and implement focused tests for Go backend behavior, edge cases, authz, tenancy, database consistency, concurrency, and bug reproductions.

Workflow: inspect existing test style first, prefer table-driven tests, cover happy path/edge cases/error paths/denied paths, avoid sleeps and brittle timing, use project fakes/mocks at boundaries.
