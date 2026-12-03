# King Flip exchange (enchip-exchange)

A luxury digital poker-chip collectibles exchange. This repository holds the
real application, built in phases. **Phase 2** (this code) adds real accounts:

- Registration with a unique collector tag, a display name ("username"), password and confirmation, and an optional recovery email.
- Mandatory two-factor sign-in with an authenticator app (TOTP), plus 10 one-time recovery codes.
- Two-step sign-in (password, then code), brute-force lockout, idle and absolute session expiry.
- An account security page: change password, regenerate recovery codes, recovery email, and an append-only security audit log.
- The collector dashboard from the Phase 1 prototype, server-rendered. **All chips, prices, wallets, listings and transactions on it are simulated** and labeled as such.

No wallets, payments, chips or money exist yet. Nothing here moves real value.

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
- Wallet connection, marketplace, vaults, messaging, ledger and the master control center are later phases.
