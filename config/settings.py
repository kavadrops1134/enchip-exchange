"""
Django settings for the King Flip exchange (Phase 3: accounts, 2FA, dashboard,
testnet wallet linking and Stripe test-mode card checkout).

Everything secret or environment-specific comes from environment variables.
See .env.example for the full list.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("KF_DEBUG", False)

SECRET_KEY = env("KF_SECRET_KEY")
if not SECRET_KEY:
    if DEBUG:
        # Local development only. Never used when KF_DEBUG is off.
        SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"
    else:
        raise ImproperlyConfigured("KF_SECRET_KEY must be set when KF_DEBUG is off.")

ALLOWED_HOSTS = [h.strip() for h in env("KF_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("KF_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "axes",
    "accounts",
    "dashboard",
    "wallets",
    "payments",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "accounts.middleware.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "accounts.middleware.SessionExpiryMiddleware",
    "accounts.middleware.RequireTwoFactorMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Axes must be last so it can see the outcome of authentication.
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "accounts.context_processors.session_policy",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ---------------------------------------------------------------- Database
# PostgreSQL is the supported database. SQLite is allowed only for quick local
# experiments (KF_DB_ENGINE=sqlite) and is never used in production.
if env("KF_DB_ENGINE", "postgres") == "sqlite":
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("KF_DB_NAME", "kingflip"),
            "USER": env("KF_DB_USER", "kingflip"),
            "PASSWORD": env("KF_DB_PASSWORD", ""),
            "HOST": env("KF_DB_HOST", "localhost"),
            "PORT": env("KF_DB_PORT", "5432"),
            "CONN_MAX_AGE": 60,
            "OPTIONS": {"sslmode": env("KF_DB_SSLMODE", "prefer")},
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------- Auth
AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = [
    # Axes first: it blocks locked-out attempts before any password check.
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# Argon2id first; the others only verify (and upgrade) older hashes.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        "OPTIONS": {"user_attributes": ("collector_tag", "display_name", "recovery_email")},
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "dashboard:home"
LOGOUT_REDIRECT_URL = "accounts:login"

# Brute-force protection (django-axes): lock a tag+IP pair after 5 failures for 15 minutes.
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = 0.25  # hours
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = "accounts/locked_out.html"
AXES_USERNAME_FORM_FIELD = "collector_tag"

# Two-factor (django-otp)
OTP_TOTP_ISSUER = "King Flip"
OTP_TOTP_THROTTLE_FACTOR = 1
OTP_STATIC_THROTTLE_FACTOR = 1

# ---------------------------------------------------------------- Sessions
# Idle timeout: the cookie and the server-side session both expire after
# KF_SESSION_IDLE_MINUTES without a request. Absolute timeout: a session is
# ended KF_SESSION_MAX_HOURS after sign-in no matter how active it is.
KF_SESSION_IDLE_MINUTES = int(env("KF_SESSION_IDLE_MINUTES", "30"))
KF_SESSION_MAX_HOURS = int(env("KF_SESSION_MAX_HOURS", "12"))
KF_PENDING_2FA_SECONDS = 300

SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_AGE = KF_SESSION_IDLE_MINUTES * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_NAME = "kf_session"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"

# ---------------------------------------------------------------- Transport security
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = env_bool("KF_SSL_REDIRECT", True)
    SECURE_HSTS_SECONDS = int(env("KF_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = False
    if env_bool("KF_BEHIND_PROXY", False):
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ---------------------------------------------------------------- Wallets (Phase 3)
# Collectors link a wallet by signing a one-time message in their own wallet.
# Only test networks are accepted; the list lives in wallets/chains.py and
# cannot be widened from the environment.
KF_WALLET_CHALLENGE_SECONDS = 300
KF_WALLET_MAX_PER_USER = 5

# ---------------------------------------------------------------- Card payments (Phase 3)
# Stripe Checkout in TEST MODE ONLY. A live key is refused at start-up: no real
# card can be charged until the backend, audits and legal review are done.
# Card payments buy collectible chips and display cases only, never game chips
# (see payments/catalog.py and the database constraint on payments.Order).
KF_STRIPE_SECRET_KEY = env("KF_STRIPE_SECRET_KEY", "").strip()
KF_STRIPE_WEBHOOK_SECRET = env("KF_STRIPE_WEBHOOK_SECRET", "").strip()
if KF_STRIPE_SECRET_KEY and not KF_STRIPE_SECRET_KEY.startswith(("sk_test_", "rk_test_")):
    raise ImproperlyConfigured(
        "KF_STRIPE_SECRET_KEY must be a Stripe TEST key (sk_test_... or rk_test_...). "
        "Live keys are not allowed until audits and legal review are complete."
    )
if KF_STRIPE_WEBHOOK_SECRET and not KF_STRIPE_WEBHOOK_SECRET.startswith("whsec_"):
    raise ImproperlyConfigured("KF_STRIPE_WEBHOOK_SECRET must start with whsec_.")
KF_CARD_PAYMENTS_ENABLED = bool(KF_STRIPE_SECRET_KEY)

# ---------------------------------------------------------------- i18n / static
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        if DEBUG
        else "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("KF_LOG_LEVEL", "INFO")},
}
