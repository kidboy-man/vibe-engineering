# Go Backend Engineering

- Check the `go` line in `go.mod` before using newer language or library features.
- Take `context.Context` as the first parameter of request-scoped or cancellable work, and pass it on. Do not store it in a struct.
- Handle every error. Ignoring one with `_` needs a comment that says why.
- Wrap with context: `fmt.Errorf("load invoice %s: %w", id, err)`. Compare with `errors.Is` and `errors.As`, never by message.
- Handle an error once: log it or return it, not both.
- Return errors instead of panicking. Panic only for programmer errors that cannot be handled.
- Define interfaces where they are used, not next to the implementation, and keep them small.
- Use constructors for dependencies. Avoid `init()` and mutable package-level state.
- Every goroutine needs an owner, a way to stop and a place for its error to go. Use `errgroup` for related work.
- Run `go test -race` on code that uses goroutines, channels or shared state.
- Use the project's logger. If there is none, use `log/slog` with structured fields.
- Use table-driven tests when cases share the same steps. Name each case after the behavior.
- Run `gofmt`, `go vet` and the project's linter on what you changed.
