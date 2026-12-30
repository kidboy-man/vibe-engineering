# Testing and Verification

- Write a failing test first for new behavior and for every bug fix, then the smallest change that passes it. Skip this for renames, formatting, docs, generated code and plain wiring.
- Never weaken, skip or delete a test to get a green run. Change an existing test only when the required behavior changed or the test is wrong, and say which.
- Test behavior through the public interface, not implementation details.
- Cover error paths, boundaries and denied access, not only the happy path.
- Keep tests deterministic: no sleeps, no real network, no dependence on order or the current time.
- Fake the boundaries. Use real external services only in tests marked as integration tests.
- Find the project's own commands in the README, Makefile, package scripts or CI config before inventing one.
- Run the narrowest relevant test first, then the package, then integration tests if the change crosses a boundary, then lint, type check and build. A clean build does not show that the behavior is right.
- If something cannot be run, name it and say why.
