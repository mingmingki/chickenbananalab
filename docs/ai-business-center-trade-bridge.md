# ChickenBananaTrade read-only revenue bridge

## Scope
ABCHICKEND Business Center receives a minimized, authenticated USDT snapshot from ChickenBananaTrade. The source of truth is the existing reconciled realized economic journal (CLOSE + REDUCE), using exchange-reported net PnL where present. Day/month use Asia/Seoul dates and the same realization basis; terminal position count and win rate use the existing completed-lifecycle summary. Do not subtract the fee from net again, add deposits, or add this number to KRW business sales. Equity and cashflow-adjusted account metrics stay unknown unless an explicitly verified source supplies them. API JSON fallback deliberately excludes close-only periods rather than conflating them.

The dashboard retains last received aggregate and labels stale data after 30 minutes. Missing or disabled sources are not zero. New snapshot ingress is off unless ABCHICKEND_TRADE_SNAPSHOT_KEY has at least 32 characters; HMAC authenticates exact body, timestamps are bounded, duplicate observation is idempotent, altered duplicate is rejected. Only sanitized summary fields are stored; never include positions, raw journals, exchange credentials, user session cookies, or strategy settings.

## Verify in local/staging
- Use the existing isolated `tools/test_business_center.py` command. It blocks outbound network and uses a temp SQLite database.
- `python3 -m unittest core.test_trade_revenue_protocol -v`
- `python tools/test_business_center.py test core.test_trade_revenue_ingress core.test_trade_revenue_protocol core.test_business_center --noinput`
- Review migration 0048 and the relevant live-schema migration plan before any deployment; existing main is not merged by this change.
- Sender default is stdout-only; verify with a nonproduction fixture or permitted read-only observation. The source snapshot code checked in the autotrader repository says it is not a validated deployable release; do not install or run its trading components. On the authorized existing VM, a separate read-only reporter can call the existing canonical report functions. No direct OKX API calls.

## Live deployment prerequisites (not automatic)
1. Complete migration and available hosting regression checks for the existing web deployment. Install the bridge on a verified branch; deploy approved changes only. Never overwrite the live database. Migration 0048 creates a separate snapshot table.
2. Provision a new, dedicated random HMAC key (not trading API keys) using an approved secret store. Make it available only to the website process and the read-only reporter; do not print or commit it, and do not use the key to authenticate any orders. The receiver remains disabled with no key. Use only HTTPS and the fixed endpoint.
3. Audit the reporting identity, read-only filesystem access, and current trader code before enabling a separate systemd timer. Do not alter trader unit, settings, credentials, entry/exit behavior, or journals. Copy exporter to independent reporting directory, not the trading release. Ensure no write access to trade data. Example command after approval:
   `PYTHONDONTWRITEBYTECODE=1 /opt/autotrader/.venv/bin/python /opt/abchickend-reporter/trade_snapshot_export.py --trader-root /opt/autotrader --user-dir /opt/autotrader/users/REPORTING_ACCOUNT --send`
4. Test once with the signed aggregate, then use a timer every 10 minutes. Limit network destination to the fixed ABCHICKEND website and alert on failures. The exporter stops on mismatched canonical reads or missing source. Never retry indefinitely. It outputs only acceptance status on successful send. Do not use browser cookies, OKX credentials or a trading session to populate the website.
5. Inspect the staff-only dashboard. Use database retention for old snapshots as a later maintenance task; never delete trade journals. Keep KRW revenue and USDT investment PnL separate unless a verified FX rate and explicit reporting policy are applied.

## Verification
The pure protocol tests use synthetic fixtures. Any direct user-requested read-only live report is separate from development testing; no account data is committed in this repository.

## Test record
- Standalone protocol tests: 5 passed.
- Isolated Django run (business center, trade ingress, protocol): 28 passed, system checks 0 issues. No real credentials or production data in tests. A separate authorized live read-only journal report succeeded; its amounts are intentionally not committed. Production activation remains disabled.
