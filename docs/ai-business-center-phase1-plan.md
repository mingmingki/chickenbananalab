# AI Business Center phase 1 · implementation plan

Scope: staff-only Korean dark navy operations dashboard, using this deployment's
real content and writer queue metadata. Both configured ABCHICKEND domain names
are shown as domain aliases, not independent measured properties. No external
connection or paid/publishing handler is installed. Unknown costs stay unknown.

Implementation follows the existing Django authorization and URL conventions.
A database-backed scheduler is preferable to the existing subprocess writer:
durable requests, history, atomic claims and limits can be enforced without
invoking paid code or relying on process-local state. No new queue service.

1. Write behavior tests for safe reports, staff/method/CSRF boundaries, disabled
   defaults, idempotent requests, claims, overlap, limits, pause and retry errors.
2. Add job/run models and migration seeding two paused allowlisted definitions.
   Implement atomic conditional claims before reading mutable scheduling state.
   Keep the claim through handler completion; fail closed after worker death.
3. Add internal metadata reports, scheduler once/loop command, staff actions and
   responsive dashboard; add staff navigation without changing existing writer.
4. Verify with standalone test settings (never load .env), temporary SQLite only;
   document migration/staging worker instructions, limitations and integrations.

Review focus: concurrent SQLite/PostgreSQL claims, manual run idempotency,
midnight limits including retries, pause racing completion, unsafe DB handler keys,
exception sanitization, no per-domain invented metrics or estimated charges.

Implementation was performed in an isolated feature worktree; the coding session
left commit and push to the supervising review. No other worktree, production DB or environment is
modified. Supervisor performs final verification before any integration.
