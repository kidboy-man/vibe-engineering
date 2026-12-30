# Backend Engineering

## Architecture

- Follow the project's existing architecture, even if you would have chosen another.
- For new code with no established structure, use ports and adapters: domain logic does not import transport, database, cache or broker code, and the consumer defines the interface it needs.
- Keep handlers thin: parse, validate, authorize, call the service, translate the response.
- Pass dependencies in explicitly. No hidden globals or service locators.
- Add an abstraction only when it removes real duplication or coupling.

## APIs

- Validate input at the boundary.
- Return structured errors with stable codes. Never expose stack traces, SQL or internal names.
- Keep public APIs backward compatible unless the user asked for a breaking change.

## Consistency and Retries

- Work out what happens on partial failure, retry, duplicate delivery and concurrent writes before writing a multi-step operation.
- Make every retryable operation idempotent, and say how: a key, a unique constraint or a state check.
- Keep transactions small. No network calls inside one without a stated reason.
- Handle poison messages and backpressure in consumers. Do not retry forever.
- Never store or calculate money in floating point. Use integer minor units or a decimal type, and keep the currency with the amount.

## Running in Production

- Set a timeout on every external call.
- Bound retries and add backoff.
- Shut down cleanly: stop taking work, finish or hand back what is in progress, then exit.
- Give a service with dependencies a health or readiness check.
- Log failures and critical steps with enough context to trace one request. Add metrics where someone would act on them.

## Dependencies

- Use the standard library or a dependency the project already has before proposing a new one.
- When proposing one, name its maintenance state, license and transitive weight.
