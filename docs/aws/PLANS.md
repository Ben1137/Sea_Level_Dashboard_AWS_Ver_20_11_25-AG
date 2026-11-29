# User plans on AWS: free, premium, admin

Everyone signs in with Google through Cognito. Cognito decides **who** the user is; the API decides
**what** they may see. Every rule is enforced on the server (`backend/shared/access.py`, applied in
`backend/app.py`); the page only shows it.

| | Free | Premium | Admin |
|---|---|---|---|
| Who | any Google account (signs in once) | Cognito group **`premium`** | `ADMIN_EMAILS` (Ben + manager) |
| Measurements (graph, table, map, CSV, tides, analytics, "current level") | up to **today 00:00** Israel time | **live**, every minute | live |
| Forecasts (Kalman, Ensemble, ARIMA, all models) | up to **72 h**, computed from data up to 00:00 | up to **72 h** | up to 2000 h |
| Waves / mariners forecast, IMS alerts | yes | yes | yes |
| Calibration correction, Reports, raw CSV, user plans (**Users** tab) | — | — | yes |

`FORECAST_MAX_HOURS` (72) and `PREMIUM_GROUP` (`premium`) are template parameters / environment variables.

## How a user becomes premium

```
User → "Upgrade" (REACT_APP_UPGRADE_URL, the payment page)
     → pays
     → payment system → POST https://<site>/api/billing/webhook        (signed, see below)
                         → Lambda adds the user to the Cognito group "premium"
     → payment page returns the user to https://<site>/?upgraded=1
     → the page renews the Google/Cognito token → the token now says "premium" → live data
```

* Cancellation, refund or expiry: the same webhook with `"status": "canceled" | "expired" | "refunded"`
  removes the user from the group. The change reaches the user at their next token renewal (≤ 1 hour).
* Manual changes (test accounts, a customer who paid by invoice): **Users** tab → e-mail → *Make premium* /
  *Back to free* (admins only, `POST /api/admin/users/plan`).
* The user must have signed in once before they can be made premium (Cognito creates the user then).

### Webhook contract (provider-neutral)

```
POST /api/billing/webhook
X-Billing-Timestamp: <unix seconds>
X-Billing-Signature: hex( HMAC-SHA256( secret, "<timestamp>." + raw body ) )
Content-Type: application/json

{"email": "user@gmail.com", "status": "active", "event_id": "evt_123"}
```

* `status` active / trialing / paid / renewed → premium; canceled / expired / unpaid / refunded / past_due → free.
* The secret (≥ 32 random characters) lives in Secrets Manager; pass its ARN as `BILLING_SECRET_ARN`.
  Without it the webhook answers 501 and only admins can change plans.
* Requests older than 5 minutes or with a wrong signature get 401. The route has no Cognito authorizer.
* It must be called through the CloudFront address (`https://<site>/api/billing/webhook`), because the API
  only accepts traffic that came through CloudFront.
* Each provider (Stripe, PayPlus, Cardcom, Tranzila, Meshulam…) signs its own way. Once the payment
  provider is chosen, a small adapter verifies that provider's signature and calls `set_plan` — the
  rest stays the same. **Open decision: which payment provider MAPI uses.**

### Where it runs

`BillingFunction` (same container image) handles `/api/admin/users/*` and `/api/billing/webhook`. It runs
**outside the VPC** because it talks to the Cognito API and the private subnets have no internet route; it
never touches the database. Its IAM role can only list users and add/remove them from groups in this pool.

## Who may sign in

`SIGNUP_MODE=open` (default): any Google account with a verified e-mail. To refuse someone, add the
address or domain to SSM `/sealevel/<env>/blocked-users` (comma-separated; `-` = nobody). Admins are never
blocked. `SIGNUP_MODE=allowlist` brings back the closed beta (`/sealevel/<env>/allowed-users`).

## On-prem (until AWS is live)

No sign-in there, so there are no free users: everyone gets live data (`ANON_TIER=premium`, the default)
and forecasts up to 72 h; the browser on the server itself is admin. Set `ANON_TIER=free` in
`backend\.env` to show the free view instead.

## Checks after deploying

1. Sign in with a private Gmail → badge **Free**, date-range note "data up to <today> 00:00", forecast
   menu stops at 72 h, graph ends at midnight.
2. Users tab (as Ben) → make that Gmail premium → sign out/in → badge **Premium**, graph live.
3. Back to free → after sign out/in the graph ends at midnight again.
4. `curl -X POST https://<site>/api/billing/webhook -d '{}'` → 401 (or 501 before the secret exists).
