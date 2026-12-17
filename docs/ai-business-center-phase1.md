# ABCHICKEND AI Business Center · phase 1

Staff URL: `/dashboard/business-center/`. Available from the staff account menu
and existing admin navigation. Uses the existing authenticated staff/superuser
predicate and login redirect. The standalone Korean dashboard uses only local
CSS, no third-party fonts/scripts, ads, telemetry or external account checks.
GET is read-only. Mutations require staff authentication, POST and CSRF; the only
actions are `run`, `pause`, `resume`. A request queues work in the DB, never starts
a subprocess or invokes a handler in a web request.

## Data and scope

The repository config lists `www.abchickend.com` and
`www.chickenbananalab.com` as domain aliases, with a canonical redirect. Existing
Post/VisitLog/writer rows have no site dimension. The screen therefore labels
counts **current deployment DB**, never attributes the same count independently
to both domains, and shows site visits/revenue/integrations as **미연결**.
The domain cards describe configured aliases, not verified DNS, reachability or
live integration status. Separate properties require an approved data integration.

Content totals and cumulative post views come from Post. Writer queue status,
today's completed items, existing enabled setting, limits, last/next execution
and AI usage logs come from the existing tables. Reading this screen does not
create writer settings or alter the existing writer/cron. Existing enabled paid
writer operation is reported, not controlled or disabled here.

No billed cost source exists; costs are **알 수 없음**, not zero or token-price
estimates. Nullable run cost/currency fields are reserved for a future approved
actual billing integration. This phase never fills them.

## Durable scheduler

Migration `0047_business_center_jobs` adds definitions and run records and seeds
two **paused** jobs, once per 1440 minutes, at most four attempts per local day:

* `content_inventory`: current counts of published posts, drafts, queue statuses.
* `duplicate_quality`: exact lower/trim-normalized duplicate title/keyword group
  counts, missing title/summary/search description, existing failed AI-review
  counts and queue items processing for more than one hour. This is a metadata
  report, not an AI quality judgment; no body, document, keyword text or personal
  data is copied into reports. SQLite LOWER has its native Unicode limitations.

Handlers only SELECT existing content/queue metadata. Only scheduler definitions
and audit records are written. There are no configurable commands, import paths,
URLs, prompts or executable payloads. The fixed Python handler allowlist is the
execution boundary; an unknown key gets `HANDLER_NOT_ALLOWED`, a failed run, and
is paused. No paid AI or publishing handler exists.

`BusinessJob` stores enabled/paused state, interval, limit, bounded attempts,
retry counter, durable manual request/requester, last/next timestamps and a UUID
claim. `BusinessJobRun` stores trigger, requester, attempt, start/end, status,
aggregate JSON result, log summary and error code. History is paginated.

* A manual request on a paused job runs **one** check, leaving its schedule paused.
  Duplicate pending/running requests are rejected. Scheduling resumes explicitly.
* Resume makes the job due now; repeating resume does not reset its schedule.
* Pause clears pending requests and retries. In-flight work finishes normally,
  then remains paused. No thread/process is forcibly killed by a web action.
* Every attempt, including failed/manual/retry attempts, counts toward the daily
  limit, using Django's configured timezone (currently Asia/Seoul). The next day
  uses local midnight. Model DB constraints enforce limits 1–100, intervals
  5–10080 minutes, attempts 1–3. This screen deliberately does not edit these.
* `HANDLER_ERROR` stores no raw exception text or traceback. Active schedules retry
  after 60 then 120 seconds, at most three attempts total. After exhaustion the
  normal interval starts a new cycle. Success resets the retry counter. A daily
  limit delays the next active attempt until at least local midnight. Manual
  requests cannot bypass a retry backoff or daily limit. Paused one-shots do not
  automatically retry.
* Every claim is a conditional UPDATE before mutable scheduling reads, within
  one atomic transaction. SQLite serializes the first write; PostgreSQL locks
  the row. A partial unique constraint also prevents two running records for
  one definition. Handler execution happens after claim commit, outside the
  transaction, while the persisted token prevents overlap. Completion and staff
  actions serialize on the same row.
* There is **no expiring lease or automatic stale reclaim**. If a worker dies
  after claiming, the run stays running and the definition stays locked. This
  deliberately prevents a slow/live process being overlapped. Stop **all** worker
  instances and prove the previous process is dead before an operator marks its
  run failed (`WORKER_INTERRUPTED`), records finished_at/summary, clears the job's
  claim_token/claimed_at, resets retries and pauses it in one DB transaction.
  Keep the audit row. This is an explicit operator recovery, outside phase 1 UI.
* Scheduled cadence is completion time + interval; there is no catch-up flood
  for missed intervals. Each tick considers each due definition once. Reports
  count all relevant DB metadata; they are not capped samples. Very large tables
  may require indexes/query budgets before adopting this worker at scale.

## Local isolated verification

The provided runner imports standalone settings, suppresses legacy dotenv loads,
blocks Python socket connections, uses synthetic fixtures, disables publishing
signals through INDEXNOW_ENABLED=False, and uses a fresh temporary SQLite DB and
temporary media/static roots. It never imports production settings or opens the
repository's db.sqlite3. Temporary directories are removed on normal exit.

```sh
python tools/test_business_center.py
python tools/test_business_center.py check
python tools/test_business_center.py makemigrations --check --dry-run
```

Additional existing test labels can be supplied after `test`. The runner requires
the repository's installed dependencies. Its settings are for verification only;
do not use them to serve or run a persistent scheduler.

## Later staging migration and worker

No deployment, production migration, service installation or production action
was performed as part of this change. After supervisor verification, use an
independent staging environment with synthetic/approved data and its own DB.
Review migration plan and backup that staging DB first. These are instructions,
not commands to run against a live environment:

```sh
python manage.py showmigrations core --settings=config.staging_settings
python manage.py migrate --plan --settings=config.staging_settings
python manage.py migrate --settings=config.staging_settings
python manage.py run_business_scheduler --once --settings=config.staging_settings
python manage.py run_business_scheduler --loop --poll-seconds 30 --settings=config.staging_settings
```

`config.staging_settings` is an operator-provided example name, not a shipped
production configuration. It must explicitly select an isolated DB, disable
external notifications/publishing, and keep credentials separate. Migration leaves
jobs paused, so starting the worker alone does not execute a report. A staff
request or explicit resume is required. `--once` and `--loop` are mutually
exclusive and one is required. Poll interval is 1–300 seconds. SIGTERM/SIGINT in
loop mode completes the current report and then exits. A forced kill can require
the recovery described above. A scheduler DB failure exits nonzero for systemd
to restart; it does not silently drop a claim or run an unbounded retry loop.

Staging-only service template: [systemd sample](../deploy/business-center-staging.service.example).
It assumes staging SQLite is under `/srv/abchickend-staging/var/` and the venv and
source are read-only. Adjust paths/user locally. It is never installed/enabled
by this implementation. `PrivateNetwork` and restricted address families enforce
no outbound integration for the staging SQLite worker. A future PostgreSQL
configuration requires explicit review of network restrictions. The sample uses
`--skip-checks` after separately running Django checks to avoid loading unrelated
legacy URL modules inside each internal worker start.

## Future integrations require separate approval

Separate domain/source identities and consented analytics ingestion; verified
revenue/settlement imports; actual currency/billed cost; approved providers with
hard monetary limits/reservations and reconciliation; explicit publication review
and idempotency; notifications/alerting with approved destinations; retention and
stale-run recovery tooling. Add capability-specific handlers and tests only after
approval. No generic shell/URL runner, traffic generation, visits, clicks,
comments, external accounts, messaging or unreviewed publishing is authorized.

## Verification record

See the final handoff for commands, actual results and any remaining limitations.
No commit, push, merge or production change is part of this handoff.

**Supervisor verification:** the 15 targeted business-center Django tests completed successfully (temporary SQLite), including the Django system check. The final presentation-only site list identifies abchickendblog.com explicitly as not yet connected; Python syntax and diff were checked after that display change. Full additional regression and live/staging checks remain pending. No main merge, production migration, deployment, or API spending.
