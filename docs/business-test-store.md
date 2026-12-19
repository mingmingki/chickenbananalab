# AI Business Center — phase 6: sandbox storefront and channel attribution

## Scope
- Owner-only test storefront: freeze an explicitly approved digital product, its ZIP fingerprint/version and KRW price; listing disabled by default.
- Orders use a random ID and fixed amount. Server-side confirmation is claimed once and ambiguous outcomes use read-only reconciliation. No provider cancellation endpoint is called.
- Download requires the authenticated order owner, matching file fingerprint and a freshly verified, fully paid/unrefunded DONE response. Partial/full cancellation revokes access to future downloads; already delivered files cannot be recalled.
- Test orders and receipts are isolated from real income and expenses. No real financial transaction is authorized by this implementation.
- For an explicitly approved active demand pilot, generate editable promotion drafts and tagged URLs for the website, Korean blog and overseas community. The signed pilot cookie records the initial channel label; the report counts deduplicated submitted answers, not visitor nationality, total visits or sales. No external posts are automatically sent.

## Configuration
Disabled by default. For a separate HTTPS test environment, explicitly set:
- ABC_STORE_NICE_SANDBOX_ENABLED=True
- ABC_STORE_NICE_SANDBOX_CLIENT_KEY: a NICEPAY sandbox Server approval / Basic auth client key (S2_ format)
- ABC_STORE_NICE_SANDBOX_SECRET_KEY: its paired sandbox secret key
- ABC_STORE_NICE_SANDBOX_ORIGIN: HTTPS origin matching SITE_DOMAIN exactly (no trailing slash/path/query).
Keep secrets in the deployment secret manager/environment only, never in source, logs, client code or chat. Legacy Toss settings are ignored. Only fixed NICEPAY sandbox hosts are used; the key format itself cannot establish whether a key belongs to a test account, so use credentials issued by the sandbox, never production credentials. Use a separate test database and test accounts. Apply migrations 0063 and 0064 in that environment.

NICEPAY Basic is the preferred vendor based on the earlier cost decision; promotion conditions and subscription/merchant approval must be confirmed before contracting. Official pricing: https://start.nicepay.co.kr/homepage/price.do . REST sandbox documentation: https://github.com/nicepayments/nicepay-manual and https://start.nicepay.co.kr/manual/admin/developers/info.do .
The code integrates the NICEPAY hosted sandbox card payment flow, server confirmation and read-only lookup. Browser uses only sandbox-pay.nicepay.co.kr; server uses only sandbox-api.nicepay.co.kr. Cross-site POST verifies the provider authentication signature and signed order state; it does not approve or modify the order. A short-lived signed ticket then requires the authenticated owner and CSRF-protected explicit confirmation. Signed approval/lookup response, order ID, TID, exact amount, currency, card method and full refundable balance are verified. Actual provider sandbox connection is not verified without paired test credentials. Local automated tests mock the gateway. No merchant account or payment has been created.

## Verification and release gates
- Isolated AI Business Center regression suite excludes the existing unrelated business-info fixture module.
- Previous layout was checked on 390px and 1280px widths. NICEPAY tests check sandbox SDK URL, callback signature, session-independent return, owner-only approval, request shape, mismatched/tampered responses and cancellation. The NICEPAY SDK itself has not yet been exercised with actual sandbox credentials.
- Before public commercial release: verify actual test-mode payment and lookup with genuine test credentials, failure/cancellation/partial cancellation and provider-side reconciliation, merchant eligibility/contract, customer-facing terms/refund and privacy notices, tax/settlement handling, customer support, and a separately reviewed production payment implementation.
- Production deployment, public sales, real payments/refunds, external promotion publishing, live financial ledger changes and restarting the stopped automation were not performed.
