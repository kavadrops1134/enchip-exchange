# King Flip exchange (enchip-exchange)

A luxury digital poker-chip collectibles exchange. This repository holds the
real application, built in phases. **Phase 2** (this code) adds real accounts:

- Registration with a unique collector tag, a display name ("username"), password and confirmation, and an optional recovery email.
- Mandatory two-factor sign-in with an authenticator app (TOTP), plus 10 one-time recovery codes.
- Two-step sign-in (password, then code), brute-force lockout, idle and absolute session expiry.
- An account security page: change password, regenerate recovery codes, recovery email, and an append-only security audit log.
- The collector dashboard from the Phase 1 prototype, server-rendered. **All chips, prices, wallets, listings and transactions on it are simulated** and labeled as such.

**Phase 3** (this code) adds, in test mode only:

- **Wallet connection.** Collectors connect a browser wallet (MetaMask, Coinbase Wallet, Rabby, Brave and other EIP-6963 wallets), prove ownership by signing a one-time Sign-In with Ethereum (EIP-4361) message, see their linked addresses and disconnect them. Only public addresses are stored; private keys and seed phrases never reach the app. Only Ethereum Sepolia and Base Sepolia test networks are accepted.
- **Debit and credit card checkout** with Stripe Checkout (Stripe's hosted page). Only Stripe **test** keys are accepted; the app refuses to start with a live key, and the database refuses live-mode orders. Cards buy **collectible chips and display cases only**. King Flip game chips are free, have no cash value and can never be bought (catalog guard, model guard and a database constraint).

No real money or crypto moves. Chips, prices and portfolio data are still simulated.

## Stack

| Concern | Choice |
| --- | --- |
| Web framework | Django 5.2 LTS (security support to April 2028) |
| Database | PostgreSQL 16 (psycopg 3) |
| Password hashing | Argon2id (`argon2-cffi`), Django password validators, 12+ characters |
| Two-factor | `django-otp` TOTP (RFC 6238) and static recovery codes, with built-in throttling and replay protection |
| Brute-force lockout | `django-axes`, 5 failures per tag + IP, 15 minute cooloff |
| Sessions | Django database sessions, HttpOnly + SameSite cookies, Secure in production |
| Headers | CSP (no inline or third-party scripts), HSTS, X-Frame-Options DENY, nosniff |
| Static files | WhiteNoise |

No cryptography is implemented by hand.

## Run it locally

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
docker compose up -d db              # or point KF_DB_* at any PostgreSQL 16
set -a; . ./.env.example; set +a     # dev settings
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000/register/, create an account and scan the QR code
with any authenticator app.

### Turn on test card payments (optional)

1. Create a free Stripe account and stay in **Test mode**.
2. Copy the test secret key (`sk_test_...`) from https://dashboard.stripe.com/test/apikeys into `KF_STRIPE_SECRET_KEY`.
3. For local webhooks, install the Stripe CLI and run `stripe listen --forward-to 127.0.0.1:8000/payments/stripe/webhook/`; put the `whsec_...` it prints into `KF_STRIPE_WEBHOOK_SECRET`.
4. Pay with test card `4242 4242 4242 4242`, any future date, any CVC.

The order page also asks Stripe for the result directly, so it updates even before the webhook arrives.

### Try wallet linking

Install MetaMask (or another wallet), switch it to Sepolia, open `/wallet/` and press Connect. Signing costs nothing.

Run the tests (needs the database running):

```bash
python manage.py test
```

## Where things are

- `accounts/` users, registration, sign-in, 2FA, session expiry and CSP middleware, audit log
- `dashboard/` the dashboard view; `dashboard/demo.py` generates the simulated portfolio
- `dashboard/templatetags/kf.py` server-rendered chip and chart SVG
- `templates/`, `static/` page templates and the Phase 1 stylesheet

## Known gaps (planned for later phases)

- Recovery email is stored but not verified or used; no mail provider yet.
- TOTP secrets and recovery codes are stored as django-otp stores them (secret in the database, recovery codes in plain form). Production needs encrypted database storage and, ideally, hashed recovery codes.
- Hardware-key (WebAuthn/passkey) MFA, required for the master admin, is not built yet.
- No list of active sessions or "sign out everywhere" button (changing the password does sign out other sessions).
- Wallets: only browser-extension and in-wallet-browser wallets (EIP-1193/6963). Phone wallets via QR code (WalletConnect / Reown) need a project ID and are a follow-up. Smart-contract wallets (EIP-1271 signatures) are not verified yet.
- Card orders are recorded but nothing is delivered to a vault yet; that needs the marketplace and double-entry ledger. No refunds or disputes handling yet.
- Marketplace, vaults, messaging, ledger and the master control center are later phases.
