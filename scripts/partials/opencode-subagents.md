## Available Custom Subagents

The vibe-engineering kit installs these global subagents under `~/.config/opencode/agents/`:

- `backend-tech-lead` — review TRDs, architecture, module boundaries, API/data-model changes
- `go-backend-implementer` — implement Go backend changes with TDD, clean architecture, and focused verification
- `security-data-reviewer` — security and data-safety review (authz, tenant isolation, tokens, RLS, unsafe logs)
- `db-operations-reviewer` — review migrations, queries, transactions, indexes, backfills, rollout safety
- `tdd-test-engineer` — design and implement focused tests for behavior, edge cases, authz, tenancy, concurrency

Delegate to them by name when the task matches their scope.
