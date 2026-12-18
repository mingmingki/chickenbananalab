# AI Business Center — phase 6: sandbox storefront and channel attribution

## Scope
- Owner-only test storefront: freeze an explicitly approved digital product, its ZIP fingerprint/version and KRW price; listing disabled by default.
- Orders use a random ID and fixed amount. Server-side confirmation is claimed once and ambiguous outcomes use read-only reconciliation. No provider cancellation endpoint is called.
- Download requires the authenticated order owner, matching file fingerprint and a freshly verified, fully paid/unrefunded DONE response. Partial/full cancellation revokes access to future downloads; already delivered files cannot be recalled.
- Test orders and receipts are isolated from real income and expenses. No real financial transaction is authorized by this implementation.
- For an explicitly approved active demand pilot, generate editable promotion drafts and tagged URLs for the website, Korean blog and overseas community. The signed pilot cookie records the initial channel label; the report counts deduplicated submitted answers, not visitor nationality, total visits or sales. No external posts are automatically sent.

## Configuration
Disabled by default. For a separate HTTPS test environment, explicitly set:
- ABC_STORE_TEST_ENABLED=True
- ABC_STORE_TEST_CLIENT_KEY: a Toss individual test client key starting test_ck_
- ABC_STORE_TEST_SECRET_KEY: its paired test secret key starting test_sk_
- ABC_STORE_TEST_ORIGIN: HTTPS origin matching SITE_DOMAIN exactly (no trailing slash/path/query).
Keep secrets in the deployment secret manager/environment only, never in source, logs, client code or chat. Live keys are rejected. Use a separate test database and test accounts. Apply migrations 0063 and 0064 in that environment.

Toss documentation: https://docs.tosspayments.com/guides/v2/payment/integration and https://docs.tosspayments.com/reference
The code integrates the hosted v2 card payment flow, server confirmation and read-only lookup. Actual provider sandbox connection is not verified without paired test credentials. Local tests mock the gateway and browser SDK.

## Verification and release gates
- Isolated AI Business Center regression suite excludes the existing unrelated business-info fixture module.
- Browser checkout mock verified on 390px and 1280px widths; button invokes card payment with the immutable server-side KRW amount.
- Before public commercial release: verify actual test-mode payment and lookup with genuine test credentials, failure/cancellation/partial cancellation and provider-side reconciliation, merchant eligibility/contract, customer-facing terms/refund and privacy notices, tax/settlement handling, customer support, and a separately reviewed production payment implementation.
- Production deployment, public sales, real payments/refunds, external promotion publishing, live financial ledger changes and restarting the stopped automation were not performed.
