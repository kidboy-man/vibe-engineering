# Database

Treat every schema or data change as a production change.

## Schema Changes

- Keep migrations backward compatible with the version of the code that is still running.
- For a destructive change, expand first: add the new structure, write to both, backfill, switch reads, then remove the old one in a later release.
- Run large backfills separately from the schema change, in bounded batches that can resume.
- Avoid long locks on busy tables. Build indexes concurrently where the database supports it.
- Say how to roll back or fix forward before you run it.
- Never run a migration on a shared, staging or production database without explicit approval.

## Queries

- Name the columns. No `SELECT *` in production code.
- Put a limit or pagination on every list, and avoid N+1 queries.
- Justify each new index by the query that needs it.
- Choose the isolation level or lock on purpose when writes can race. Prefer a unique constraint over a check in code.
- Reuse the project's repository and transaction patterns.
