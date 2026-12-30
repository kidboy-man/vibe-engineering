# Security and Data Safety

- A logged-in user is not automatically allowed. Check permission, ownership and tenant on every access, and deny when unclear.
- Test the denied path as well as the allowed one.
- Every query, cache key, log line, event and background job must stay within its tenant.
- Never hardcode, print, log or commit secrets, tokens, auth codes or personal data. Redact them in examples and summaries.
- Do not read `.env`, key files or production config unless the task needs it and the user agreed.
- Treat IDs, paths, URLs, headers and file contents from outside as untrusted.
- Use parameterized queries. Never build SQL, shell commands, templates or paths from untrusted input.
- Escape untrusted output for where it is shown, HTML included (XSS).
- For outbound requests to a user-supplied URL, restrict the hosts (SSRF).
- Never deserialize untrusted data into executable or arbitrary types.
- Rate-limit login, codes and other guessable or expensive endpoints. Make codes and tokens expire and work once.
- Give new roles, tokens and defaults the least access that works.
- Use the project's authentication and cryptography libraries. Do not write your own.
