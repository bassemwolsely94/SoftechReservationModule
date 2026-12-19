"""
ElRezeiky Pharmacy Operations Platform — Django Settings
Production configuration for Windows Server deployment
"""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path
from decouple import config
from datetime import timedelta

from config.cache_config import build_caches

# Force UTF-8 (with replacement) on stdout/stderr so emoji / Arabic / em-dash in
# our logs never crash the cp1256 Windows console. Settings load on every entry
# point (manage.py, ASGI/daphne, wsgi, `python -c`), so this covers them all.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

# ── Python 3.14 + Django 4.2 compatibility patch ─────────────────────────────
# Django 4.2's BaseContext.__copy__ calls super().__copy__() which in Python
# 3.14 returns a super-proxy object that doesn't support attribute assignment.
# Patched here (before Django initialises) so every changelist/template works.
def _patch_django_context():
    try:
        from django.template.context import BaseContext
        def _py314_copy(self):
            cls = self.__class__
            duplicate = cls.__new__(cls)
            duplicate.__dict__.update(self.__dict__)
            duplicate.dicts = self.dicts[:]
            return duplicate
        BaseContext.__copy__ = _py314_copy
    except Exception:
        pass

if sys.version_info >= (3, 14):
    _patch_django_context()
# ─────────────────────────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config('SECRET_KEY', default='')

DEBUG = config('DEBUG', default=False, cast=bool)

# Django admin has no 2FA (N0/H9): off unless asked for — not tied to DEBUG, because the office dev server
# runs DEBUG on the LAN (full audit 2026-11-15, SEC-4). Turn on for a maintenance window only.
DJANGO_ADMIN_ENABLED = config('DJANGO_ADMIN_ENABLED', default=False, cast=bool)

# Accept WhatsApp / Meta webhook events without a signature when the app secret is unset. Local webhook
# experiments only; was implied by DEBUG until the full audit (SEC-4).
WEBHOOK_ALLOW_UNSIGNED = config('WEBHOOK_ALLOW_UNSIGNED', default=False, cast=bool)

# Signing key for JWTs, portal sessions, delivery-tracking / PBX-recording links and
# (when OMNI_CREDENTIALS_KEY is unset) the encryption of stored channel credentials.
# A missing or placeholder key would make all of those forgeable, so a non-DEBUG
# process refuses to start without a real one. Dev (DEBUG=True) and the test runner
# fall back to a throwaway per-process key.
_RUNNING_TESTS = len(sys.argv) > 1 and sys.argv[1] == 'test'

# A test run ignores .env for every SOFTECH write / gate / alert switch (…_ENABLED, …_WRITE,
# COUPON_GUARD_…, …_AUTO_APPROVE, …_NOTIFY, …) and takes the code default instead — the value
# the tests are written against. Without this a production .env (writers ON) made every
# "gate off by default" test fail. Tests that need a gate open use override_settings.
# SOFTECH_TESTS_ALLOW_LIVE=True keeps .env for a deliberate run against a TEST server.
# Every TAX_ETA_* value (system, addresses, logins) also takes its code default (empty), so a server
# whose .env points at ETA's pre-production never logs in to ETA from a test (role sweep check-login).
if _RUNNING_TESTS and not config('SOFTECH_TESTS_ALLOW_LIVE', default=False, cast=bool):
    import re as _re
    _GATE_KEY = _re.compile(r'(_ENABLED|_WRITE|_WRITER|_AUTO_APPROVE|_AUTO_TOPUP|_UPDATE_PATIENTDATA|_NOTIFY)$'
                            r'|^COUPON_GUARD_|^TAX_ETA_')
    _env_config = config

    def config(key, *args, **kwargs):          # noqa: F811 — test-run wrapper
        if _GATE_KEY.search(key) and 'default' in kwargs:
            value, cast = kwargs['default'], kwargs.get('cast')
            if isinstance(value, str) and cast is bool:
                return value.strip().lower() in ('1', 'true', 'yes', 'on')
            return cast(value) if (cast and isinstance(value, str)) else value
        return _env_config(key, *args, **kwargs)

# 'change' covers the placeholders in deploy/*.env.example (CHANGE, CHANGE-to-a-long-random-value) as well as
# change-me. `check --deploy` only warns about them, so without this a copied template would pass release.sh.
if not SECRET_KEY or SECRET_KEY.lower().startswith('change'):
    if DEBUG or _RUNNING_TESTS:
        # Replace the placeholder too, not only an empty key: the .env.example value is public, so a DEBUG
        # process that kept it signed tokens anyone with the repo could forge (full audit 2026-11-15,
        # SEC-1). The throwaway key changes on every restart — set a real key to stay logged in.
        if SECRET_KEY and not _RUNNING_TESTS:
            sys.stderr.write('WARNING: SECRET_KEY is the .env.example placeholder — using a throwaway key '
                             'for this process. Set a long random SECRET_KEY in .env.\n')
        _throwaway_key = 'dev-only-insecure-' + os.urandom(16).hex()
        SECRET_KEY = _throwaway_key
    else:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured(
            'SECRET_KEY is missing or still the placeholder. Set a long random value in .env '
            '(python -c "import secrets; print(secrets.token_urlsafe(50))").'
        )

# Production must list its hostnames; '*' is only a DEBUG convenience.
ALLOWED_HOSTS = [h.strip() for h in config(
    'ALLOWED_HOSTS', default='*' if DEBUG else 'localhost,127.0.0.1',
).split(',') if h.strip()]

# ── HTTPS / reverse-proxy hardening ──────────────────────────────────────────
# Origins allowed to POST to Django-rendered forms (the /admin/ login) — needed
# behind HTTPS on Django 4.x, e.g. "https://erp.example.com".
CSRF_TRUSTED_ORIGINS = [o.strip() for o in config('CSRF_TRUSTED_ORIGINS', default='').split(',') if o.strip()]
# Set BEHIND_HTTPS_PROXY=True ONLY when a proxy (Nginx / tunnel) terminates TLS and
# overwrites X-Forwarded-Proto — otherwise a client could claim https itself.
BEHIND_HTTPS_PROXY = config('BEHIND_HTTPS_PROXY', default=False, cast=bool)
if BEHIND_HTTPS_PROXY:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
# Network label (security N1, log only). nginx writes X-ElR-Network (internal|external) from the
# address the request arrived on; Django believes it only behind our nginx, and a missing value
# there means external. Without nginx (dev, tests) NETWORK_UNTRUSTED_ZONE stands in.
NETWORK_HEADER_TRUSTED = config('NETWORK_HEADER_TRUSTED', default=BEHIND_HTTPS_PROXY, cast=bool)
NETWORK_UNTRUSTED_ZONE = config('NETWORK_UNTRUSTED_ZONE', default='internal')
# Shared secret nginx adds as X-ElR-Proxy-Key (N3). When set, X-ElR-Network is believed only with a
# matching key, so only our nginx can label a request internal. Empty = N1 behaviour. Never logged.
NETWORK_PROXY_KEY = config('NETWORK_PROXY_KEY', default='')
# off | log only in N1 — no request is refused because of its network.
NETWORK_POLICY_ENFORCEMENT = config('NETWORK_POLICY_ENFORCEMENT', default='off' if _RUNNING_TESTS else 'log')
# SOFTECH gate (N4): off | log | enforce. Per role x zone: may a SOFTECH connection open, and may it write.
SOFTECH_GATE_ENFORCEMENT = config('SOFTECH_GATE_ENFORCEMENT', default='off' if _RUNNING_TESTS else 'log')
# Bulk-read anomaly (N5): off | log | enforce. Rows read from BULK_READ_PATHS / exports taken per user
# per hour; the first crossing alerts the admins, in enforce a non-admin is blocked for a while.
BULK_READ_ENFORCEMENT = config('BULK_READ_ENFORCEMENT', default='off' if _RUNNING_TESTS else 'log')
BULK_READ_ROWS_PER_HOUR = config('BULK_READ_ROWS_PER_HOUR', default=3000, cast=int)
BULK_EXPORTS_PER_HOUR = config('BULK_EXPORTS_PER_HOUR', default=30, cast=int)
BULK_READ_BLOCK_MINUTES = config('BULK_READ_BLOCK_MINUTES', default=30, cast=int)
# Comma-separated path prefixes; the POS sale lookups under /api/customers/ are never counted
# (apps/access/bulk_read.POS_FLOW_SEGMENTS).
BULK_READ_PATHS = tuple(p.strip() for p in config(
    'BULK_READ_PATHS', default='/api/customers/,/api/pic-analytics/').split(',') if p.strip())
# enforce on an unsafe setup (access.E003 / E004) runs as log with an ERROR line instead (N3, I5).
# Not an .env setting: only the test suite turns it off, to exercise enforce without nginx.
NETWORK_ENFORCE_GUARD = not _RUNNING_TESTS
# The live Issabel PBX (CDR MySQL) is never reached from a test run: config.issabel reports
# "not configured" and refuses to connect. ISSABEL_TESTS_ALLOW_LIVE=True for a deliberate run.
ISSABEL_CDR_LIVE = not _RUNNING_TESTS or config('ISSABEL_TESTS_ALLOW_LIVE', default=False, cast=bool)
# Seconds the trusted-network list is cached per process; 0 under tests.
ACCESS_NETWORKS_TTL = config('ACCESS_NETWORKS_TTL', default=0 if _RUNNING_TESTS else 60, cast=float)
# Proxies in front of Django that APPEND the peer to X-Forwarded-For (nginx proxy_params: 1).
# The client address is the NUM_PROXIES-th entry from the right; with 0 the header is ignored.
# Used by core.client_ip (audit IPs) and DRF's throttles (Batch 3, A-6; owner 2026-10-27: 1 on
# the VPS). Defaults to 1 behind the HTTPS proxy — with 0 there, every user would share
# nginx's 127.0.0.1 and one login-throttle bucket.
NUM_PROXIES = config('NUM_PROXIES', default=1 if BEHIND_HTTPS_PROXY else 0, cast=int)
SECURE_SSL_REDIRECT = config('SECURE_SSL_REDIRECT', default=False, cast=bool)
# Secure flag on the JWT cookies (core/auth_cookies.py). On by default whenever the
# site is served over HTTPS; off only for plain-HTTP LAN deployments.
AUTH_COOKIE_SECURE = config('AUTH_COOKIE_SECURE', default=BEHIND_HTTPS_PROXY or SECURE_SSL_REDIRECT, cast=bool)
# Owner 2026-11-01 (Batch 6, W-9): HSTS starts at one day, no sub-domains, no preload — raise later.
# Sent only on HTTPS responses, so plain-HTTP LAN installs are unaffected.
SECURE_HSTS_SECONDS = config('SECURE_HSTS_SECONDS', default=86400, cast=int)
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
X_FRAME_OPTIONS = 'DENY'
SESSION_COOKIE_HTTPONLY = True

INSTALLED_APPS = [
    # daphne MUST be first so it can serve WebSocket + HTTP via ASGI
    'daphne',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Third party
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',   # Gap-2: blacklist refresh tokens on pw change
    'corsheaders',
    'django_filters',
    'django_extensions',
    'channels',
    # Platform apps
    'apps.branches',
    'apps.catalog',
    'apps.customers',
    'apps.erp',            # ERP transaction mirror (stktransm/stktrans/localcustomers)
    'apps.reservations',
    'apps.users',
    'apps.sync',
    'apps.dashboard',
    'apps.notifications',
    'apps.transfers',
    'apps.transits',
    'apps.demand',
    'apps.chronic',
    'apps.composition',   # SOFTECH active-ingredient reconciliation pipeline
    'apps.followups',
    'apps.callcenter',
    'apps.audit',
    'apps.config',
    'apps.stockcount',
    'apps.shortage',
    'apps.vouchers',
    'apps.invoices',
    'apps.incentives',
    'apps.insurance',
    'apps.commerce',
    'apps.purchasing',
    'apps.delivery',
    'apps.rider_payouts',  # C22 / P-48 rider payout ledger — internal record, no money moves
    'apps.payments',
    'apps.analytics',
    'apps.tasks',
    'apps.procurement',
    'apps.product_experience',
    'apps.counselling',    # Project 4: drug assistant + pharmacist-approved counselling cards
    'apps.finance',
    'apps.recommendations',
    'apps.campaigns',
    'apps.whatsapp',
    'apps.omni',       # Omnichannel unification layer (doc 15) — envelopes whatsapp/pbx/callcenter
    'apps.social',     # Social channels (doc 15 Phase 3) — Messenger/Instagram/Telegram
    'apps.loyalty',
    'apps.offers',     # Offers & promotions engine (Commerce OS Phase 3 — money-critical)
    'apps.vision',     # In-house OCR engine (Phase 1 — OcrSample corpus; sales + purchasing)
    'apps.supply',     # Demand/Allocation/Procurement orchestration spine (doc 24) — reuses engines
    'apps.lineage',    # Shared transaction-lineage graph (DocumentRef/DocumentEdge) — doc 25
    'apps.softech_parallel',  # SOFTECH parallel operation — per-branch writer gates, capture, parity
    'apps.replacement',  # بدل الروشتة / buy-back case orchestration (doc 25) — Phase 0 read-only
    'apps.referral',
    'apps.pbx',
    'apps.cheques',
    'apps.enrichment',
    'apps.images',
    'apps.discount_approvals',
    'apps.approvals',
    'apps.batches',
    'apps.hr',
    'apps.rpa',  # روبوت الإدخال — SOFTECH screen RPA (design 2026-11-16)
    'apps.crews',  # الأطقم — dated cross-branch people groupings (spec 2026-11-13 §6)
    'apps.forecasting',
    'apps.insights',
    'apps.qa',
    'apps.portal',         # Customer-facing self-service portal (external, magic-link auth)
    'apps.pos_orders',     # Indirect-POS pending-order writer (SOFTECH writes gated off)
    'apps.help',           # In-app help (دليل الاستخدام) — repo content + trainer edits
    'apps.personal',       # Personal dashboard — per-user SOFTECH identity claims + configurable widgets
    'apps.gamification',   # Gamification — points, levels/titles, badges, streaks, rankings (recognition only)
    'apps.tax_invoicing',  # Tax invoices to ETA (doc 36) — drafts, review, gated submission
    'apps.stock_audit',    # Stock Transactions Audit (doc 32) — read-only stktrans mirror + checks
    'apps.pic_analytics',  # PIC Analytics (doc 33) — customer dashboard + report, read-only
    'apps.bi',             # Owner Business Intelligence — two locks (RBAC bi + named grant), company-level
    'apps.export_jobs',    # Performance Stage 4 — shared background export job + elrezeiky-jobs runner
    'apps.marketplace',    # Marketplace / delivery-platform channels (doc 38) — never writes SOFTECH, flags below
    'apps.usage_print',    # Usage-instructions receipt slip (Project 5) — read-only vs SOFTECH, flag below
    'apps.access',         # Trusted networks + request network label (security N1, log only)
    'apps.trace',          # P-58 EDA track-and-trace foundation — dormant (TRACK_TRACE_ENABLED)
    'apps.data_lifecycle', # Data lifecycle — rule register, policies, holding folder; our data only
]

MIDDLEWARE = [
    # Performance Stage 2: marks the request thread so its DB connections get the web-only
    # statement timeout (WEB_STATEMENT_TIMEOUT_ENABLED, default off). First, so a connection
    # opened by any later middleware is covered too.
    'core.middleware.statement_timeout.WebStatementTimeoutMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION  = 'config.asgi.application'

# ── DJANGO CHANNELS ───────────────────────────────────────────────────────────
# InMemoryChannelLayer: zero-config for single-process dev / small deployments.
# For multi-process production swap to RedisChannelLayer:
#   pip install channels-redis
#   CHANNEL_LAYERS = {'default': {'BACKEND': 'channels_redis.core.RedisChannelLayer',
#                                 'CONFIG': {'hosts': [('127.0.0.1', 6379)]}}}
_REDIS_URL = config('REDIS_URL', default='')
if _REDIS_URL:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels_redis.core.RedisChannelLayer',
            'CONFIG': {'hosts': [_REDIS_URL]},
        }
    }
else:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels.layers.InMemoryChannelLayer',
        }
    }

# ── DATABASE ──────────────────────────────────────────────────────────────────
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': config('PG_NAME', default='elrezeiky_db'),
        'USER': config('PG_USER', default='postgres'),
        'PASSWORD': config('PG_PASSWORD', default=''),
        'HOST': config('PG_HOST', default='localhost'),
        'PORT': config('PG_PORT', default='5432'),
        # DB_CONN_MAX_AGE (default 0 = close after every request). Under Daphne every HTTP
        # request runs on its own new thread (Django's ThreadSensitiveContext), and Django keeps
        # one connection per thread: a persistent connection is never reused by the next request
        # and stays open until its dead thread is collected. Keep 0 on Daphne; pool with
        # pgbouncer if connections run short (runbook §13.6, performance Stage 2).
        'CONN_MAX_AGE': config('DB_CONN_MAX_AGE', default=0, cast=int),
        'CONN_HEALTH_CHECKS': True,   # Django 4.1+ — validate before reuse
        'OPTIONS': {
            'connect_timeout': 10,
        },
        # Optional isolated test-DB name so concurrent `manage.py test` runs (e.g.
        # two sessions) don't fight over the single default `test_<PG_NAME>`.
        # Unset → Django's default naming (unchanged behaviour).
        'TEST': {'NAME': config('TEST_DB_NAME', default=None)},
    }
}
# A second connection to the same database, used only for audit rows that must survive a rollback
# of the caller's transaction (the SOFTECH gate's `softech_gate_denied`, N4 I2). Tests: a mirror
# of default (no second test database).
DATABASES['audit_log'] = {**DATABASES['default'], 'TEST': {'MIRROR': 'default'}}

# ── CACHE ──────────────────────────────────────────────────────────────────────
# Two aliases (performance Stage 2, config/cache_config.py; runbook §13.6):
#   default  plain caches + log dedupe + compute-once locks. Redis: fails OPEN (an error = a miss).
#   limits   every security counter (core/limits.py): DRF throttles, login unknown-identifier
#            lockout, 2FA code replay / tries, N6 proof-of-work + per-phone caps, N5 bulk-read
#            counters. Redis: fails CLOSED (an error = 503 "try again shortly"), its own DB with
#            maxmemory-policy noeviction.
# No CACHE_REDIS_URL / LIMITS_REDIS_URL (dev, tests, office) → one per-process LocMem shared by
# both aliases. MAX_ENTRIES stays high: Django's default 300 culls counters under load and silently
# removes every limit (N6 C1). Set both URLs BEFORE enabling the extra web processes, or each
# process keeps its own counts.
CACHES = build_caches(
    cache_url=config('CACHE_REDIS_URL', default=''),
    limits_url=config('LIMITS_REDIS_URL', default=''),
    max_entries=config('CACHE_MAX_ENTRIES', default=50000, cast=int),
)

# ── REST FRAMEWORK ─────────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        # Bearer header OR the httpOnly access cookie (core/auth_cookies.py)
        'core.auth_cookies.CookieJWTAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 50,
    'DATETIME_FORMAT': '%Y-%m-%dT%H:%M:%S',
    # Disable DRF's ?format= URL override so our export views can use
    # ?format=csv / ?format=xlsx as their own file-type parameter without
    # DRF intercepting it and returning 404 for unknown renderer types.
    'URL_FORMAT_OVERRIDE': None,
    # N4: an uncaught SOFTECH gate refusal -> 403 code 'softech_zone'; all else = DRF default.
    'EXCEPTION_HANDLER': 'core.exceptions.api_exception_handler',
    # Gap-1: Throttle classes applied per-view; no global throttle to avoid
    # breaking authenticated API endpoints.
    'DEFAULT_THROTTLE_CLASSES': [],
    # Throttles key on the real client, not the client-written X-Forwarded-For (A-6).
    'NUM_PROXIES': NUM_PROXIES,
    'DEFAULT_THROTTLE_RATES': {
        'login': '10/min',   # max 10 login attempts per IP per minute
        'personal_person_search': '30/hour',   # live SOFTECH personsdata search (N0/H1)
        'access_whoami': '60/min',             # network badge lookup, per client IP (N1)
        'csp_report': config('CSP_REPORT_RATE', default='60/min'),   # browsers' CSP reports (W-9)
        # Customer portal (external) magic-link request + token exchange. A link request is
        # limited per phone (whatever the IP) and per IP (Batch 6, W-5).
        'portal_request_link':    config('PORTAL_REQUEST_LINK_RATE',    default='5/hour'),
        'portal_request_link_ip': config('PORTAL_REQUEST_LINK_IP_RATE', default='30/hour'),
        'portal_auth':            config('PORTAL_AUTH_RATE',            default='10/min'),
    },
}

# ── CUSTOMER SELF-SERVICE PORTAL (external, magic-link auth) ──────────────────
# Token lifetimes in seconds. Short by design — the magic link is single-use-ish
# (signed + short TTL) and the session is re-issued on demand.
PORTAL_MAGIC_LINK_TTL = config('PORTAL_MAGIC_LINK_TTL', default=900,        cast=int)   # 15 min
PORTAL_SESSION_TTL    = config('PORTAL_SESSION_TTL',    default=12 * 3600,  cast=int)   # 12 h

# ── JWT ───────────────────────────────────────────────────────────────────────
SIMPLE_JWT = {
    # Gap-2: Reduced from 12h → 1h.  An attacker who steals an access token
    # can still use it until expiry (access tokens can't be individually
    # invalidated without a per-request DB check), so a shorter lifetime
    # shrinks the attack window.  Refresh tokens ARE blacklisted on pw change.
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=1),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,   # Gap-2: blacklist old refresh token on every rotation
    'UPDATE_LAST_LOGIN': True,
}

# ── CORS ──────────────────────────────────────────────────────────────────────
CORS_ALLOWED_ORIGINS = config(
    'CORS_ORIGINS',
    default='http://localhost:3000,http://localhost:5173'
).split(',')
CORS_ALLOW_CREDENTIALS = True

# ── STATIC & MEDIA ────────────────────────────────────────────────────────────
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
if _RUNNING_TESTS:      # tests must never write to the real media folder
    MEDIA_ROOT = Path(tempfile.mkdtemp(prefix='elrezeiky_test_media_'))
    atexit.register(shutil.rmtree, MEDIA_ROOT, ignore_errors=True)
# Data lifecycle (apps.data_lifecycle). File rules stay in preview unless this is True: set it only on the
# VPS, because MEDIA_ROOT is inside OneDrive here and its version history would keep "removed" prescriptions.
LIFECYCLE_FILE_RULES_ENABLED = config('LIFECYCLE_FILE_RULES_ENABLED', default=False, cast=bool)
# Removed files wait here for 30 days. Outside MEDIA_ROOT, so never reachable by URL.
LIFECYCLE_HOLD_ROOT = config('LIFECYCLE_HOLD_ROOT', default=BASE_DIR / 'media_hold', cast=Path)
if _RUNNING_TESTS:      # nor to the real holding folder
    LIFECYCLE_HOLD_ROOT = Path(tempfile.mkdtemp(prefix='elrezeiky_test_media_hold_'))
    atexit.register(shutil.rmtree, LIFECYCLE_HOLD_ROOT, ignore_errors=True)
# /data-health warns when the disk is this full (percent).
DATA_HEALTH_DISK_LEVEL_PERCENT = config('DATA_HEALTH_DISK_LEVEL_PERCENT', default=80, cast=int)
# Uploaded files get signed, expiring URLs (core/storage.py); /media/ is served by
# core.media.serve_media, which checks the signature. Product images stay public.
STORAGES = {
    'default':     {'BACKEND': 'core.storage.SignedMediaStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
MEDIA_URL_TTL = config('MEDIA_URL_TTL', default=6 * 3600, cast=int)   # seconds, minimum link lifetime
# Every uploaded file is capped as it streams in; Excel / CSV imports stop at a row cap
# (security Batch 6, W-8 — core/upload_safety.py). nginx still caps the whole request (50 MB).
MAX_UPLOAD_FILE_SIZE = config('MAX_UPLOAD_FILE_SIZE', default=25 * 1024 * 1024, cast=int)
MAX_IMPORT_ROWS      = config('MAX_IMPORT_ROWS',      default=50_000, cast=int)
FILE_UPLOAD_HANDLERS = [
    'core.upload_safety.UploadSizeLimitHandler',
    'django.core.files.uploadhandler.MemoryFileUploadHandler',
    'django.core.files.uploadhandler.TemporaryFileUploadHandler',
]
# True behind Nginx: Django checks the signature, Nginx sends the bytes via the
# internal /protected-media/ location (deploy/nginx.conf).
MEDIA_ACCEL_REDIRECT = config('MEDIA_ACCEL_REDIRECT', default=False, cast=bool)

# ── INTERNATIONALISATION ──────────────────────────────────────────────────────
LANGUAGE_CODE = 'ar'
TIME_ZONE = 'Africa/Cairo'
USE_I18N = True
USE_TZ = True

# ── PASSWORDS ─────────────────────────────────────────────────────────────────
# 10 characters plus Django's checks (Batch 3, A-5; owner 2026-10-27). Applied by
# apps.users.passwords on change-password, admin reset and user create.
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
     'OPTIONS': {'min_length': 10}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
# A test run hashes thousands of throw-away passwords; the production-strength PBKDF2 hash costs
# ~0.3 s each. Tests only ever compare a password with check_password, which works with any
# hasher, so a test run uses the cheap one. Real logins never run with argv[1] == 'test'.
if _RUNNING_TESTS:
    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ── LOGGING ───────────────────────────────────────────────────────────────────
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
            # Force UTF-8 on Windows so Arabic / arrow characters don't crash
            # the CP1256 console handler with UnicodeEncodeError.
            'stream': 'ext://sys.stdout',
        },
        'file': {
            # SafeTimedRotatingFileHandler rotates at midnight but never crashes
            # if the file is locked by another process (dev server + a management
            # command running concurrently) or by OneDrive sync — it keeps writing
            # to the current file and retries the rollover later.
            'class': 'config.log_handlers.SafeTimedRotatingFileHandler',
            'filename': BASE_DIR / 'logs' / 'platform.log',
            'when': 'midnight',
            'backupCount': 7,
            'formatter': 'verbose',
            'encoding': 'utf-8',
            'delay': True,
        },
    },
    'loggers': {
        'elrezeiky': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}
# Round 2, R4: every log record is redacted (passwords, API keys, bearer / JWT tokens) before any
# handler sees it — exception text from drivers can carry them (core/log_redact.py).
from core.log_redact import install as _install_log_redaction  # noqa: E402
_install_log_redaction()

# ── SYBASE (read-only, via jConnect JDBC) ─────────────────────────────────────
SYBASE_HOST     = config('SYBASE_HOST', default='localhost')
SYBASE_PORT     = config('SYBASE_PORT', default='5000')
SYBASE_USER     = config('SYBASE_USER', default='')
SYBASE_PASSWORD = config('SYBASE_PASSWORD', default='')
# Global kill-switch: True refuses EVERY non-read statement on EVERY SOFTECH
# connection (HQ + branches), whatever the per-feature *_ENABLED flags say.
# Turn it on for staging / UAT / demos. See config/sybase.py.
# P-54: the ONE instance allowed to write to SOFTECH (production VPS). Every writer gate is
# WRITER_INSTANCE and <its flag> (config/writers.py), so the office development copy can carry
# the same flags and still never write. Writer jobs are not even scheduled elsewhere.
WRITER_INSTANCE = config('WRITER_INSTANCE', default=False, cast=bool)
# A missing SOFTECH_READ_ONLY line follows the role: every non-writer copy (a worktree .env
# without the key, a fresh server) gets the driver-level lock too, not only the closed flag gates.
SOFTECH_READ_ONLY = config('SOFTECH_READ_ONLY', default=not WRITER_INSTANCE, cast=bool)
# Staging: send every branch-server connection to this host ('host' or 'host:port')
# instead of the production addresses stored in Branch.db_host.
SOFTECH_BRANCH_HOST_OVERRIDE = config('SOFTECH_BRANCH_HOST_OVERRIDE', default='')
# Exact @@servername of the SOFTECH TEST server. Capture/golden tooling refuses to run unless the
# connected server matches this name (config/sybase.py test_server_error). Empty = refuse everything.
SOFTECH_TEST_SERVER_NAME = config('SOFTECH_TEST_SERVER_NAME', default='')
# Where capture files are written (outside the repo). Empty = capture refuses to run.
SOFTECH_CAPTURE_DIR = config('SOFTECH_CAPTURE_DIR', default='')
# SOFTECH's HQ branch code. Used ONCE: on a fresh database the branch sync creates this branch as
# kind 'hq' (when no hq row exists yet) instead of 'pending'. After that Branch.kind is the authority.
SOFTECH_HQ_BRANCH_CODE = config('SOFTECH_HQ_BRANCH_CODE', default='100')
# The test runner must never reach a real SOFTECH, whatever the developer's .env
# says (several writer tests drive the live code path to prove a gate is open).
# No HQ host, every branch connection sent to an unresolvable name, and the
# read-only guard on. SOFTECH_TESTS_ALLOW_LIVE=True opts out for a deliberate
# integration run against a TEST server.
if _RUNNING_TESTS and not config('SOFTECH_TESTS_ALLOW_LIVE', default=False, cast=bool):
    SYBASE_HOST = ''
    SOFTECH_BRANCH_HOST_OVERRIDE = 'softech-disabled-in-tests.invalid'
    SOFTECH_READ_ONLY = True
    # Writer tests open each gate with its own flag; the read-only guard above still blocks
    # every real write. The P-54 tests switch this off to prove the instance lock.
    WRITER_INSTANCE = True
    for _k in ('SOFTECH_DEV_HOST', 'SOFTECH_TEST_HOST', 'SOFTECH_PROD_HOST'):
        os.environ.pop(_k, None)

# Per-feature switches for these SOFTECH writes. Like every other SOFTECH writer they
# default OFF: a write runs only where the environment deliberately turns it on
# (.env / production env — see .env.example). Checked in the view AND in the writer,
# so scheduled jobs and management commands obey them too.
PRICING_SOFTECH_WRITE_ENABLED   = config('PRICING_SOFTECH_WRITE_ENABLED', default=False, cast=bool)   # approved price/discount + classification UPDATE items
REPLICATION_REPAIR_ENABLED      = config('REPLICATION_REPAIR_ENABLED', default=False, cast=bool)      # restamp/push items to branches (manual + scheduled)
LOYALTY_SOFTECH_WRITE_ENABLED   = config('LOYALTY_SOFTECH_WRITE_ENABLED', default=False, cast=bool)   # manual purchase-points INSERT picpoints
PERSONAL_COMMENT_WRITE_ENABLED  = config('PERSONAL_COMMENT_WRITE_ENABLED', default=False, cast=bool)  # stktransm.comments / cheques.chequenote
# SOFTECH logic audit 2026-12-16 (Task 5): changed values inside existing writes. Each stays OFF until
# the owner checks it on a test copy; with it OFF the write behaves exactly as before.
PRICING_PRICE_3DP_ENABLED          = config('PRICING_PRICE_3DP_ENABLED', default=False, cast=bool)           # PRC-7 itemsaleprice/unitsaleprice rounded to 3 dp (decimal(10,3))
PRICING_TIER_NATIVE_FORMAT_ENABLED = config('PRICING_TIER_NATIVE_FORMAT_ENABLED', default=False, cast=bool)  # PRC-5 new tier code zero-padded + Arabic label sent as cp1256
OFFERS_ITEMBLOCK_ENABLED           = config('OFFERS_ITEMBLOCK_ENABLED', default=False, cast=bool)            # OFF-1 specialoffersitems.itemblock = 0 (NOT NULL column)
OFFERS_PROMO_DATETIME_ENABLED      = config('OFFERS_PROMO_DATETIME_ENABLED', default=False, cast=bool)       # OFF-2 real start time, finish 23:59:59
OFFERS_POSDISCP_REVERT_ENABLED     = config('OFFERS_POSDISCP_REVERT_ENABLED', default=False, cast=bool)      # OFF-4 restore the stored previous posdiscp
LOYALTY_PICPOINTS_NATIVE_ROW_ENABLED = config('LOYALTY_PICPOINTS_NATIVE_ROW_ENABLED', default=False, cast=bool)  # CUS-1/2 picpoints branch '100', doccode '0', transdate getdate()
# SOFTECH rehearsals and diagnostics (core/softech_switches.py): invoice «probe», coupon
# «batch-probe», clone_purchase, every writer probe_* and every diagnostic command mode that
# writes — real DML rolled back or restored; production triggers still fire, locks are held.
SOFTECH_PROBES_ENABLED          = config('SOFTECH_PROBES_ENABLED', default=False, cast=bool)

# Roles allowed to manually add/deduct customer loyalty points (POST
# /api/loyalty/customers/<id>/adjust/ — purchase points write SOFTECH picpoints).
LOYALTY_ADJUST_ROLES = frozenset(
    r.strip() for r in config('LOYALTY_ADJUST_ROLES', default='admin,supervisor,call_center').split(',')
    if r.strip()
)
# Purchase-points safety: largest manual adjustment per request (±), and how long an
# identical adjustment (customer, points, reason) is refused as a probable double post.
LOYALTY_MAX_MANUAL_ADJUST         = config('LOYALTY_MAX_MANUAL_ADJUST', default=1000, cast=int)
LOYALTY_DUPLICATE_WINDOW_SECONDS  = config('LOYALTY_DUPLICATE_WINDOW_SECONDS', default=120, cast=int)
# Referral-points deduction (owner decision D-14, 2026-11-19): the largest deduction one
# adjustment may make; more than this is admin only. A written reason is always required.
LOYALTY_REFERRAL_DEDUCT_MAX       = config('LOYALTY_REFERRAL_DEDUCT_MAX', default=500, cast=int)
# Default per-statement timeout (seconds) for INTERACTIVE queries — bounds an
# HTTP request against a slow/blocked Sybase read. jConnect enforces this as a
# socket read-timeout (fires as JZ0T3 on fetch), so keep it snappy.
SYBASE_QUERY_TIMEOUT      = config('SYBASE_QUERY_TIMEOUT', default=30, cast=int)
# Generous timeout (seconds) for the background full-sync's heavy stktrans scan,
# passed explicitly per-query. Bounded (not unlimited) so a link that dies
# mid-fetch can't wedge the every-5-min sync job forever.
SYBASE_SYNC_QUERY_TIMEOUT = config('SYBASE_SYNC_QUERY_TIMEOUT', default=300, cast=int)
# ── SOFTECH load-protection (2026-12-05) — reversible, flip to False to restore old behaviour ──
# Fix 1: on a query/fetch timeout or error, send a TDS attention (Statement.cancel())
#   so Sybase ABORTS the still-running command and frees its locks at once, instead of
#   leaving it hanging until the connection is finally closed (the consultant's report).
SYBASE_CANCEL_ON_TIMEOUT = config('SYBASE_CANCEL_ON_TIMEOUT', default=True, cast=bool)
# Fix 2: the heavy background SYNC connections read at isolation level 0 (dirty reads),
#   so our item/customer/stock scans take NO shared locks and never block the employees
#   editing those same tables in SOFTECH. Writers keep the default isolation.
SYBASE_SYNC_ISOLATION_0 = config('SYBASE_SYNC_ISOLATION_0', default=True, cast=bool)
# Fix 4: cap how many SOFTECH nodes the health probe logs into at once, so the every-few-minutes
# sweep is a trickle, not a 6-login burst against the servers. Lower = gentler on SOFTECH.
SYBASE_PROBE_CONCURRENCY = config('SYBASE_PROBE_CONCURRENCY', default=3, cast=int)
# ── Tiered sync cadence ───────────────────────────────────────────────────────
# The sync is split into two lanes so fast-changing data (stock, sales) refreshes
# often while the expensive full snapshots (items ~40s, customers ~100s) refresh
# rarely. See apps/sync/tasks.py run_fast_sync / run_slow_sync.
SYNC_FAST_MINUTES = config('SYNC_FAST_MINUTES', default=5, cast=int)
SYNC_SLOW_MINUTES = config('SYNC_SLOW_MINUTES', default=60, cast=int)
# Fix 4 off-peak throttle (reversible, OFF by default): during business hours the heavy slow
# lane (items/customers) runs at SYNC_SLOW_MINUTES_PEAK cadence instead of SYNC_SLOW_MINUTES,
# so daytime load on SOFTECH is lighter while employees work. The fast lane (stock/sales) and
# manual runs are never throttled. SYNC_PEAK_HOURS empty = no throttle (current behaviour);
# format "H-H" in Cairo local time, e.g. "9-18" (09:00–18:00).
SYNC_PEAK_HOURS = config('SYNC_PEAK_HOURS', default='')
SYNC_SLOW_MINUTES_PEAK = config('SYNC_SLOW_MINUTES_PEAK', default=180, cast=int)
# SOFTECH load telemetry (doc 30): count logins / queries / rows per job and caller,
# saved hourly in SoftechLoadStat and shown on /sync. Off under tests (they turn it on).
SOFTECH_LOAD_TELEMETRY = config('SOFTECH_LOAD_TELEMETRY', default=not _RUNNING_TESTS, cast=bool)
# Module SOFTECH writes are attributed to each approver's OWN real usercode
# (synced from the SOFTECH users table). Repairs preserve the item's original
# editor. No fabricated/service ERP user is used — every write maps to a real
# SOFTECH user. ERP_SERVICE_USERCODE is kept only as a last-resort fallback for
# fully-automated writes where no real user context exists.
ERP_SERVICE_USERCODE = config('ERP_SERVICE_USERCODE', default='')

# ── Indirect-POS writer (apps.pos_orders) ─────────────────────────────────────
# MASTER KILL-SWITCH. Default False → the writer never sends INSERT/DELETE to
# SOFTECH; /push returns a dry-run plan only. Flip to True ONLY after the live
# write path is implemented and validated against SOFTECH_TEST_HOST.
POS_WRITER_ENABLED = config('POS_WRITER_ENABLED', default=False, cast=bool)
# Returns (doc_kind 'return', SOFTECH doccode 30) on the POS screen. Owner decision D3 (UAT 2026-11-17):
# OFF = a NEW return order is refused and the screen does not offer «مرتجع»; returns already created
# keep their posting path. Not a SOFTECH writer switch.
POS_RETURNS_ENABLED = config('POS_RETURNS_ENABLED', default=False, cast=bool)
# D-11 (owner 2026-11-19): re-credit the loyalty points a sale missed when the branch points-rate read
# failed (supervisor action on the Exception Center / cmd credit_pos_missing_points). Default OFF. The
# write itself goes through the registered loyalty writer, so LOYALTY_SOFTECH_WRITE_ENABLED must be ON too.
POS_POINTS_RECOVERY_ENABLED = config('POS_POINTS_RECOVERY_ENABLED', default=False, cast=bool)
# D1 (UAT 2026-11-17): hours another branch's customer stays openable by id after a full-phone find.
CUSTOMER_FOUND_HOURS = config('CUSTOMER_FOUND_HOURS', default=12, cast=int)
# Maker-checker on ISR / GL / price-change approvals (core/maker_checker.py, UAT W5b 2026-11-17): the
# creator never approves their own document, except the admin role while this is True (the owner
# prepares and approves today). Set False once real roles are assigned (owner decision D4).
SELF_APPROVAL_ADMIN_EXEMPT = config('SELF_APPROVAL_ADMIN_EXEMPT', default=True, cast=bool)
# Usage-instructions slip (apps.usage_print, Project 5). OFF = screen hidden, API 404. Never writes SOFTECH.
USAGE_PRINT_ENABLED = config('USAGE_PRINT_ENABLED', default=False, cast=bool)

# Marketplace channels (apps.marketplace, doc 38). OFF = screen hidden, API 404. Never writes SOFTECH.
# MARKETPLACE_PUSH_ENABLED gates pushing stock/price/status OUT to a platform (default OFF; dry-run first).
MARKETPLACE_ENABLED = config('MARKETPLACE_ENABLED', default=False, cast=bool)
MARKETPLACE_PUSH_ENABLED = config('MARKETPLACE_PUSH_ENABLED', default=False, cast=bool)
# The 'fake' test adapter (shared-secret webhook, no real platform) may be chosen only in DEBUG / tests.
MARKETPLACE_ALLOW_FAKE_ADAPTER = DEBUG or _RUNNING_TESTS
# HR Attendance stage 1 (apps/hr/attendance): fingerprint punch collection by the office agent. OFF =
# the agent endpoints answer 503 and no collection is accepted. Read-only; never writes SOFTECH.
HR_ATTENDANCE_ENABLED = config('HR_ATTENDANCE_ENABLED', default=False, cast=bool)
# Linked Gates (legacy HR portal, SQL Server) as a second READ-ONLY punch source, and which source
# the day figures use ('linkedgates' | 'sessions'; anything else = 'linkedgates' + a warning); a session ends after this many hours' gap.
HR_ATTENDANCE_LINKEDGATES_ENABLED = config('HR_ATTENDANCE_LINKEDGATES_ENABLED', default=False, cast=bool)
HR_ATTENDANCE_DAY_SOURCE = config('HR_ATTENDANCE_DAY_SOURCE', default='linkedgates')
HR_ATTENDANCE_SESSION_GAP_HOURS = config('HR_ATTENDANCE_SESSION_GAP_HOURS', default=6, cast=int)
HR_ATTENDANCE_MAX_SHIFT_HOURS = config('HR_ATTENDANCE_MAX_SHIFT_HOURS', default=16, cast=int)
# A single in->out pair longer than this is flagged for review in session mode (a missed punch).
HR_ATTENDANCE_LONG_PAIR_HOURS = config('HR_ATTENDANCE_LONG_PAIR_HOURS', default=12, cast=int)
POS_WRITER_PROFILE = config('POS_WRITER_PROFILE', default='test')   # test|prod
# Wave 3 inc3: batch-write OUR POS item-selection telemetry into SOFTECH pos_cancel (the
# «المبيعات غير المخزنة» activity log — NOT a transactional/financial table). OFF until the
# owner signs off a dry-run. When False, write_pos_cancel_batch runs in dry-run only.
POS_CANCEL_WRITE_ENABLED = config('POS_CANCEL_WRITE_ENABLED', default=False, cast=bool)
# SOFTECH logic audit 2026-12-16 (Task 3). Each adds a statement / changes a value in the live POS write
# batch, so each ships OFF until the owner checks it on a test copy.
# POS-1: add stkbal.nowqtyout + qty per dispensed stock line when we save a pending order (native POS shape,
# embedded_sql.txt:2858/3323) and release exactly that on our own cancel.
POS_NOWQTYOUT_SYNC_ENABLED = config('POS_NOWQTYOUT_SYNC_ENABLED', default=False, cast=bool)
# POS-6: the last FEFO slice of a line absorbs the 0.01 rounding so the slices add up to the line total
# that the header and the payments already carry.
POS_SLICE_REFOOT_ENABLED = config('POS_SLICE_REFOOT_ENABLED', default=False, cast=bool)
# POS-7: a partial-quantity return recomputes the loose units (pharmacydiscp) for the returned qty. OFF =
# a partial return whose copied loose units would not match is refused (whole lines still return).
POS_RETURN_LOOSE_UNITS_ENABLED = config('POS_RETURN_LOOSE_UNITS_ENABLED', default=False, cast=bool)
# POS-8: refuse a live push of a named-account or credit sale with no cust_branch_code (view AND push_order).
# OFF = a logged, non-blocking warning only, and the POS-screen / return code is NOT stored (checkout exactly
# as before Task 3). ON also stores the screen's personcode and copies the sale's code into returns, which
# turns on: (1) the partial co-pay contract refund cash/credit split, (2) platform-account screen sales
# refusing cash/card, (3) contract discounts/blocks under POS_LIVE_PRICING. Owner sign-off first.
POS_REQUIRE_CUST_BRANCH_ENABLED = config('POS_REQUIRE_CUST_BRANCH_ENABLED', default=False, cast=bool)
# POS-3: availability and FEFO subtract quantities held by pending (stktrans5) sales. OFF = today's reads.
POS_PENDING_STOCK_SUBTRACT_ENABLED = config('POS_PENDING_STOCK_SUBTRACT_ENABLED', default=False, cast=bool)
# Project 3 (docs/superpowers/specs/2026-11-03-missed-sales-and-missed-calls-design.md). Both ship
# dark. Missed sales = OUR POS carts' unsold items for a known customer → reservation SUGGESTIONS a
# person confirms; missed calls = automatic call-back in the existing queue (call-center pool).
MISSED_SALES_ENABLED = config('MISSED_SALES_ENABLED', default=False, cast=bool)
MISSED_SALES_MIN_AGE_MINUTES = config('MISSED_SALES_MIN_AGE_MINUTES', default=60, cast=int)
MISSED_SALES_EXPIRE_DAYS = config('MISSED_SALES_EXPIRE_DAYS', default=14, cast=int)
# C28: call-centre call items as a second source (OFF until the owner agrees — they chose
# "our POS only" for Project 3); a call must be this many days old before it can be suggested.
MISSED_SALES_CALLCENTER_ENABLED = config('MISSED_SALES_CALLCENTER_ENABLED', default=False, cast=bool)
MISSED_SALES_CALL_WAIT_DAYS = config('MISSED_SALES_CALL_WAIT_DAYS', default=2, cast=int)
MISSED_CALL_CALLBACKS_ENABLED = config('MISSED_CALL_CALLBACKS_ENABLED', default=False, cast=bool)
MISSED_CALL_OPEN_HOUR = config('MISSED_CALL_OPEN_HOUR', default=9, cast=int)
MISSED_CALL_CLOSE_HOUR = config('MISSED_CALL_CLOSE_HOUR', default=23, cast=int)
MISSED_CALL_DUE_MINUTES = config('MISSED_CALL_DUE_MINUTES', default=15, cast=int)
# Feature 1 (/supply): write our engine's monthly_avg → SOFTECH stkbal.monthlyqty
# (معدل الإستهلاك). OFF = /supply propose+approve work but execute is refused (409).
# Flip True ONLY after a reviewed dry-run + a validated rollback write-probe.
SALES_RATE_WRITER_ENABLED = config('SALES_RATE_WRITER_ENABLED', default=False, cast=bool)
# Feature 2 (/supply): generate a SOFTECH ISR (طلب توريد, stockisr) from our engine
# for a requesting branch → flows into native اعتماد → إذن الصرف. OFF = dry-run plan
# only. Flip True ONLY after a validated rollback ISR-probe on a real serial.
ISR_WRITER_ENABLED = config('ISR_WRITER_ENABLED', default=False, cast=bool)
# Feature 2: allow scheduled/CLI generation to AUTO-APPROVE (stockisrm.israpp=1) without
# a human review step in /supply. OFF by default (human-in-the-loop). Needs ISR_WRITER_ENABLED.
ISR_AUTO_APPROVE_ENABLED = config('ISR_AUTO_APPROVE_ENABLED', default=False, cast=bool)
# Branch transfers (spec 2026-11-29): write a SOFTECH doc 125 «إذن صرف لفرع» directly
# (apps/transfers/writer_125.py). OFF by default; the S0 rollback probe never needs it.
TRANSFER_125_WRITER_ENABLED = config('TRANSFER_125_WRITER_ENABLED', default=False, cast=bool)
# Doc 24 Phase 4: send actionable supply-case alerts (new urgent case / supplier availability
# matching waiting customers / unresolved 3-7 days) from the daily sweep to admin/supervisor/
# purchasing. Once-per-case (dedup_once) + capped per sweep. OFF by default — enable after
# reviewing the queue volume on /supply. The sweep itself still runs and keeps cases current.
SUPPLY_CASE_NOTIFY = config('SUPPLY_CASE_NOTIFY', default=False, cast=bool)
# Batch 2b (/supply): write the max-stock COVERAGE window into SOFTECH
# stkbal.maxnowqtymonths (the field SOFTECH multiplies by monthlyqty to derive the
# maxnowqty ceiling). OFF = dry-run plan only (nothing written). Flip True ONLY after
# a reviewed dry-run + rollback write-probe. Independent of the rate gate on purpose.
COVERAGE_WRITER_ENABLED = config('COVERAGE_WRITER_ENABLED', default=False, cast=bool)
# When the coverage write runs, ALSO set the derived stkbal.maxnowqty
# (= monthlyqty × maxnowqtymonths) instead of leaving it for SOFTECH's own recompute.
# OFF by default — owner confirms from a dry-run whether SOFTECH needs the stored max too.
COVERAGE_WRITE_MAXQTY = config('COVERAGE_WRITE_MAXQTY', default=False, cast=bool)
# After each successful engine run, the scheduler tops up coverage: items with no
# coverage get COVERAGE_AUTO_TOPUP_MONTHS, stale maxes are refreshed; coverages set on
# purpose are never changed. Needs COVERAGE_WRITER_ENABLED too. Owner chose option (a)
# on 2026-09-28 → set 'both' in .env (branch servers + server 100's copies of the
# branches). Code default stays 'node'; branch 100's own rows are never written.
COVERAGE_AUTO_TOPUP_ENABLED = config('COVERAGE_AUTO_TOPUP_ENABLED', default=False, cast=bool)
# SOFTECH user groups (usergroup codes) that may operate /supply (approve/execute rates,
# ISRs, توزيعة) and start a quick engine run, on top of the app roles — see
# apps/purchasing/access.py. Default: 10 Administrator, 19 مخزن, 21 كارت صنف,
# 27 Internal Auditor (owner, 2026-10-02).
SUPPLY_ERP_GROUPS = config('SUPPLY_ERP_GROUPS', default='10,19,21,27')
# SOFTECH user groups whose members approve their own branch's outgoing branch transfers
# (apps/transfers/approval.py). 11 = «مدير صيدلية».
TRANSFER_APPROVER_ERP_GROUPS = config('TRANSFER_APPROVER_ERP_GROUPS', default='11')
# Automatic demand-engine runs (owner, 2026-10-02: Sunday + Wednesday nights, Cairo).
# The rates it produces still need a human to approve/execute in /supply; coverage is
# topped up automatically afterwards. OFF by default.
DEMAND_ENGINE_SCHEDULE_ENABLED = config('DEMAND_ENGINE_SCHEDULE_ENABLED', default=False, cast=bool)

# Finance GL (Plan 2, Ruling P22): the 08:30 daily drafting job (SOFTECH -> draft ledger entries).
# OFF by default until the COA, opening balances and posting rules are in; «تحديث الآن» (draft-now)
# works either way.
GL_DRAFTING_SCHEDULE_ENABLED = config('GL_DRAFTING_SCHEDULE_ENABLED', default=False, cast=bool)

# SOFTECH parallel operation: daily 07:30 recheck of per-document parity cases (read-only on SOFTECH).
SOFTECH_PARITY_RECHECK_ENABLED = config('SOFTECH_PARITY_RECHECK_ENABLED', default=False, cast=bool)

# Project 2 (docs/superpowers/specs/2026-11-03-phone-scan-and-daily-counts-design.md) — ship dark.
# CAMERA_SCAN_ENABLED: 📷 button on every item search (phone camera reads the barcode; no backend).
# DAILY_COUNT_ENABLED: small daily stock counts (20 items per salesperson, blind, reviewed); also
# needs BranchSettings.daily_count_enabled per pilot branch. Never writes to SOFTECH.
CAMERA_SCAN_ENABLED = config('CAMERA_SCAN_ENABLED', default=False, cast=bool)
DAILY_COUNT_ENABLED = config('DAILY_COUNT_ENABLED', default=False, cast=bool)
DEMAND_ENGINE_SCHEDULE_DAYS    = config('DEMAND_ENGINE_SCHEDULE_DAYS', default='sun,wed')
DEMAND_ENGINE_SCHEDULE_HOUR    = config('DEMAND_ENGINE_SCHEDULE_HOUR', default=1, cast=int)
DEMAND_ENGINE_SCHEDULE_MINUTE  = config('DEMAND_ENGINE_SCHEDULE_MINUTE', default=0, cast=int)
COVERAGE_AUTO_TOPUP_MONTHS  = config('COVERAGE_AUTO_TOPUP_MONTHS', default=1.5, cast=float)
COVERAGE_AUTO_TOPUP_TARGET  = config('COVERAGE_AUTO_TOPUP_TARGET', default='node')
# Optional per-branch storecode override for the rate writer (JSON not needed —
# code map lives in settings if ever required): SALES_RATE_STORE_MAP = {}
# Commerce-OS Phase 3: allow the offers engine to ATTACH computed discounts onto a
# real POS order (still PG-only; the SOFTECH push is the existing writer). OFF until
# an owner-reviewed live dry-run signs it off (design doc step 5).
POS_OFFERS_EXECUTION_ENABLED = config('POS_OFFERS_EXECUTION_ENABLED', default=False, cast=bool)
# Commerce Document engine (quotations / retail invoices / hospital allocation
# grids).  Phase 1 = data + pricing only; the flag gates the UI/API surface that
# later phases add.  OFF until the engine is proven.
COMMERCE_DOCS_ENABLED = config('COMMERCE_DOCS_ENABLED', default=False, cast=bool)
# Channel A: let a FLAT-RATE offer push its % to items.posdiscp (master data, all
# cashier sales) via the discount_approvals writeback. OFF until owner-reviewed.
POS_OFFERS_POSDISCP_WRITE_ENABLED = config('POS_OFFERS_POSDISCP_WRITE_ENABLED', default=False, cast=bool)
# SOFTECH manager-override usercode stamped on stktransm5.supp_main_code for an
# offer-discounted order, so a discount above the seller's normal ceiling is
# pre-authorized (the DB-recorded equivalent of the Ctrl+M / OFFERS override).
POS_OFFERS_OVERRIDE_USERCODE = config('POS_OFFERS_OVERRIDE_USERCODE', default='89')
# Channel B: write our gift/spend-threshold/single-item-percent offers into SOFTECH's
# native `specialoffers` promo table (runs at the cashier). OFF until owner-reviewed.
POS_OFFERS_PROMO_WRITE_ENABLED = config('POS_OFFERS_PROMO_WRITE_ENABLED', default=False, cast=bool)
# (Historically blocked points sales from the writer.) We now compute personnewbal correctly
# (points = Σ floor(net × custdiscounts[rep, itemcode_alt3]/100); SOFTECH copies it at
# finalization), so points-eligible sales are ALLOWED. Set True only to force them native again.
POS_BLOCK_POINTS_SALES = config('POS_BLOCK_POINTS_SALES', default=False, cast=bool)
# Reject out-of-stock items from the live writer (we don't write حجز 80, so an OOS line can't
# finalize — matches native منع الصرف). See apps/pos_orders/stock.py.
POS_ENFORCE_STOCK = config('POS_ENFORCE_STOCK', default=True, cast=bool)
# softech_branch_ids where SOFTECH's reservation system (نظام الحجز) is ENABLED — there an OOS line
# is written as a حجز (item_partno='Reservation', placeholder expiry) and the cashier's finalization
# auto-creates the حجز 80. Elsewhere OOS is rejected (native منع الصرف). Comma-separated, e.g. "130,140".
POS_RESERVATION_BRANCHES = [b.strip() for b in config('POS_RESERVATION_BRANCHES', default='').split(',') if b.strip()]
POS_DEFAULT_SELLER_USERCODE = config('POS_DEFAULT_SELLER_USERCODE', default='')
# Read authoritative branch prices/tax/cost live from the branch DB when preparing
# an order (SELECT only). Default False → use the catalog mirror (offline-safe).
POS_LIVE_PRICING = config('POS_LIVE_PRICING', default=False, cast=bool)
# D-18 server-side checkout (docs/architecture/39_POS_SERVER_CHECKOUT.md). OFF = the POS screen runs
# today's create → offers → ready → push sequence unchanged. ON = one POST /api/pos-orders/checkout/
# that prices, splits نقدى/آجل on the server and hands the order to the SAME writer. Not a SOFTECH
# writer flag: the write itself stays behind POS_WRITER_ENABLED (doc 39 §3, S6).
POS_SERVER_CHECKOUT = config('POS_SERVER_CHECKOUT', default=False, cast=bool)
# Optional one-branch rollout: comma list of SOFTECH branch codes (e.g. "130"). Empty = every branch.
POS_SERVER_CHECKOUT_BRANCHES = [b.strip() for b in config('POS_SERVER_CHECKOUT_BRANCHES', default='').split(',')
                                if b.strip()]
# Connection charset for the POS writeback path. MUST be 'iso_1': the writer pre-encodes each string to
# cp1256 bytes carried as latin-1 and sends them through this connection so Arabic (patientname, comments,
# batch labels…) lands verbatim in the cp1256 columns. CHARSET='cp1256' GARBLES Arabic to '?' (verified);
# 'utf8' is rejected by the server. Only the writer uses it; global reads are unchanged. See writer._enc_arabic.
POS_WRITE_CHARSET = config('POS_WRITE_CHARSET', default='iso_1')
# Authority-aware discount validation at /ready (live read of custdiscounts/managerdiscount).
# ON: joins resolved (item category=items.itemstoreclassif; seller=managerdiscount.personcode;
# customer=channel default CashCust/HomeDlvry for cash/delivery). Acts only on resolved data
# and only escalates ABOVE the contracted rate, so it never false-rejects; contract/insurance
# individual-customer mapping is unconfirmed and skipped. Set False to disable the live read.
POS_DISCOUNT_AUTHORITY = config('POS_DISCOUNT_AUTHORITY', default=True, cast=bool)

# ── Supplier-invoice writeback (apps/invoices Track B) ───────────────────────
# Master kill-switch for writing OCR'd supplier invoices into SOFTECH as FINAL
# purchase documents (stktransm/stktrans, doccode 10 / 120). Default False → the
# writer only PREPARES + builds a dry-run plan; nothing is sent to SOFTECH. Flip
# to True ONLY after validating the live path against SOFTECH_TEST_HOST (the final
# insert fires SOFTECH's stock-receive + weighted-avg-cost + supplier-balance triggers).
# Structured-OCR engine for supplier invoices: 'auto' (Gemini if GEMINI_API_KEY
# set, else the best free local engine — Tesseract+Arabic, then easyOCR),
# 'gemini', 'tesseract' or 'easyocr'. Lets the pharmacy run invoice extraction at
# zero API cost. See apps/invoices/engines.py.
INVOICE_OCR_ENGINE      = config('INVOICE_OCR_ENGINE', default='auto')
# In 'auto' mode, run the free engine first and escalate to Gemini only when the
# free result's quality score (fraction of lines with a name + a plausible price)
# is below this threshold. Higher = escalate more often (more accuracy, more cost).
INVOICE_OCR_ESCALATE_THRESHOLD = config('INVOICE_OCR_ESCALATE_THRESHOLD', default=0.6, cast=float)
# PDF render resolution. 300 DPI is Tesseract's sweet spot for printed Arabic;
# raise for tiny print, lower for speed. Applies to the invoice-bundle renderer.
INVOICE_PDF_DPI         = config('INVOICE_PDF_DPI', default=300, cast=int)
# Pre-enhance scanned pages before free OCR (autocontrast + deskew + upscale).
INVOICE_OCR_ENHANCE     = config('INVOICE_OCR_ENHANCE', default=True, cast=bool)
# Extra, opt-in image-perfecting steps (applied by preprocess.enhance_for_ocr AFTER
# the base enhance). Each is off by default — turn on and A/B via the benchmark,
# since the best combination is scan-quality dependent and they cost time.
INVOICE_OCR_EQUALIZE    = config('INVOICE_OCR_EQUALIZE', default=False, cast=bool)   # histogram equalize (uneven lighting)
INVOICE_OCR_SHARPEN     = config('INVOICE_OCR_SHARPEN', default=False, cast=bool)    # unsharp mask (soft/blurry scans)
INVOICE_OCR_BINARIZE    = config('INVOICE_OCR_BINARIZE', default=False, cast=bool)   # Sauvola adaptive binarization (faint/shadowed scans)
# Field voting: also run RapidOCR and prefer its digits for the numeric columns
# (slower — adds a second OCR pass — but more accurate prices). Off by default.
INVOICE_OCR_FIELD_VOTING = config('INVOICE_OCR_FIELD_VOTING', default=False, cast=bool)
# Tesseract (free local OCR). The binary path and a tessdata dir that contains
# ara.traineddata (+ eng). On Windows the binary is usually at
# 'C:\\Program Files\\Tesseract-OCR\\tesseract.exe'. Leave TESSDATA_PREFIX blank
# to use the binary's bundled tessdata (must already include Arabic).
TESSERACT_CMD             = config('TESSERACT_CMD', default='')
TESSERACT_TESSDATA_PREFIX = config('TESSERACT_TESSDATA_PREFIX', default='')
INVOICE_WRITER_ENABLED  = config('INVOICE_WRITER_ENABLED', default=False, cast=bool)
INVOICE_WRITER_PROFILE  = config('INVOICE_WRITER_PROFILE', default='test')   # test|prod
INVOICE_DEFAULT_USERCODE = config('INVOICE_DEFAULT_USERCODE', default='')    # fallback buyer usercode
INVOICE_WRITE_CHARSET   = config('INVOICE_WRITE_CHARSET', default='cp1256')
# Audit 2026-12-16 PUR-2: numbers in the live purchase/return batch rounded half-up to the SOFTECH column
# scale as fixed-point text (off = the pre-audit str(float) text). PUR-3: every statement's @@error counts
# and any error rolls the document back (off = the pre-audit rule: last statement's @@error, row counts
# decide). Both change the live batch — OFF until one probe_invoice purchase and return on the test copy.
PURCHASE_FIXED_LITERALS_ENABLED     = config('PURCHASE_FIXED_LITERALS_ENABLED', default=False, cast=bool)
PURCHASE_STRICT_BATCH_ERROR_ENABLED = config('PURCHASE_STRICT_BATCH_ERROR_ENABLED', default=False, cast=bool)

# ── Gift-coupon stocking (apps/vouchers/coupons.py) ──────────────────────────
# One coupon serial = one purchase line on EACH item from supplier 1268 into HQ.
# See docs/architecture/SOFTECH_GIFT_VOUCHER_STOCKING.md
COUPON_POINTS_ITEM      = config('COUPON_POINTS_ITEM', default='102230')   # COUPON FOR POINTS
COUPON_SERVED_ITEM      = config('COUPON_SERVED_ITEM', default='118639')   # COUPON SERVED TO CUSTOMER
COUPON_SUPPLIER         = config('COUPON_SUPPLIER', default='1268')        # هدايا الاداره لخدمة العملاء
COUPON_BRANCH           = config('COUPON_BRANCH', default='100')           # HQ
COUPON_BATCH_SIZE       = config('COUPON_BATCH_SIZE', default=200, cast=int)
COUPON_MIN_EXPIRY_DAYS  = config('COUPON_MIN_EXPIRY_DAYS', default=730, cast=int)
COUPON_PRINT_TITLE      = config('COUPON_PRINT_TITLE', default='قسيمة مشتروات من صيدليات الرزيقى بقيمة 50ج.م')
# ── A/P reconciliation writeback (سداد allocations → chequestrans + stktransm) ──
# Records reconstructed allocations of EXISTING vouchers to invoices. NEVER creates
# a cheques row (irreversible). OFF by default (human-in-the-loop, no rollback net).
AP_RECONCILE_WRITER_ENABLED    = config('AP_RECONCILE_WRITER_ENABLED', default=False, cast=bool)
# A test run must NEVER reach live SOFTECH, whatever .env says (tests that exercise
# the live path opt back in with override_settings + a mocked connection).
if len(sys.argv) > 1 and sys.argv[1] == 'test':
    AP_RECONCILE_WRITER_ENABLED = False
AP_RECONCILE_UPDATE_PATIENTDATA = config('AP_RECONCILE_UPDATE_PATIENTDATA', default=False, cast=bool)
# Kill-switch for the owner's auto-approve policy (recon_actions.auto_approve). When
# False, rounds propose + hold but approve nothing, so nothing new reaches the writer.
AP_RECONCILE_AUTO_APPROVE      = config('AP_RECONCILE_AUTO_APPROVE', default=True, cast=bool)
AP_RECONCILE_DEFAULT_USERCODE  = config('AP_RECONCILE_DEFAULT_USERCODE', default='')

# ── بدل الروشتة live workflow (doc 25 Phase 1) ──
# Master switch for SOFTECH postings FROM a case (purchase / contract sale / product sale legs).
# OFF ⇒ every leg returns the writer's dry-run plan. The invoices / POS writers keep their own
# gates (INVOICE_WRITER_ENABLED / POS_WRITER_ENABLED) as a second, independent lock.
REPLACEMENT_POSTING_ENABLED = config('REPLACEMENT_POSTING_ENABLED', default=False, cast=bool)
if len(sys.argv) > 1 and sys.argv[1] == 'test':
    REPLACEMENT_POSTING_ENABLED = False

# ── Market-shortage SOFTECH writeback (items.itemmodified=صنف نواقص, itemcode_alt2=تحذير) ──
# Kill-switch: keep False until validated on the demo item; confirm/revert then stays
# LOCAL (queued) and the retry job pushes when SOFTECH is reachable.
SHORTAGE_SOFTECH_WRITE_ENABLED = config('SHORTAGE_SOFTECH_WRITE_ENABLED', default=False, cast=bool)
SHORTAGE_WARNING_TEXT = config('SHORTAGE_WARNING_TEXT', default='صنف ناقص جدا بالسوق المصري!!!')

# ── Phantom substitution (مبيعات وهمية) detector ─────────────────────────────
# Flag items whose "sales" are mostly patient buy-backs (bought from internal
# buy-back accounts, re-sold on contract) — over-ordered by the demand sheet.
# STRONG = ratio ≥ 0.50; WATCH = ratio ≥ 0.30 with ≥100 buyback units (massively-
# sold items). Detector runs inline in the engine run unless disabled here.
PHANTOM_FLAG_THRESHOLD    = config('PHANTOM_FLAG_THRESHOLD',    default=0.50, cast=float)
PHANTOM_WATCH_THRESHOLD   = config('PHANTOM_WATCH_THRESHOLD',   default=0.30, cast=float)
PHANTOM_WATCH_MIN_BUYBACK = config('PHANTOM_WATCH_MIN_BUYBACK', default=100,  cast=float)
PHANTOM_SCAN_IN_ENGINE_RUN = config('PHANTOM_SCAN_IN_ENGINE_RUN', default=True, cast=bool)
# Order-qty reduction is DORMANT by default — flag/monitor only. When enabled (or
# passed per engine run), the recommended qty is scaled by the order-% but kept
# above a small genuine cushion (SAFETY_FLOOR_WEEKS × weekly genuine demand).
PHANTOM_APPLY_REDUCTION   = config('PHANTOM_APPLY_REDUCTION',   default=False, cast=bool)
PHANTOM_SAFETY_FLOOR_WEEKS = config('PHANTOM_SAFETY_FLOOR_WEEKS', default=1.0, cast=float)
# 'strong' (ease-in default) → reduce STRONG-tier only; WATCH stays monitor-only.
# 'all' → reduce both tiers. Overridable per run via phantom_reduce_tier.
PHANTOM_REDUCE_TIER       = config('PHANTOM_REDUCE_TIER',       default='strong')

# ── Cash & inventory optimization (docs/architecture/22) ─────────────────────
# 📈 Demand-spike over-purchase: recent=qty_90d/3, prior=(qty_365d−qty_90d)/9.
# STRONG = new-burst (prior<0.15) OR recent/prior≥10× (cap-eligible); WATCH = 6–10×.
# The order cap is REVIEW-GATED (item.spike_confirmed) AND opt-in per run — cut to
# CAP_MONTHS of coverage at the recent rate only when both hold.
CASH_SPIKE_MIN_RECENT      = config('CASH_SPIKE_MIN_RECENT',      default=5.0,  cast=float)
CASH_SPIKE_STRONG_RATIO    = config('CASH_SPIKE_STRONG_RATIO',    default=10.0, cast=float)
CASH_SPIKE_WATCH_RATIO     = config('CASH_SPIKE_WATCH_RATIO',     default=6.0,  cast=float)
CASH_SPIKE_NEW_BURST_PRIOR = config('CASH_SPIKE_NEW_BURST_PRIOR', default=0.15, cast=float)
CASH_SPIKE_CAP_MONTHS      = config('CASH_SPIKE_CAP_MONTHS',      default=1.0,  cast=float)
CASH_SPIKE_DETECT_IN_ENGINE_RUN = config('CASH_SPIKE_DETECT_IN_ENGINE_RUN', default=True, cast=bool)
CASH_APPLY_SPIKE_CAP       = config('CASH_APPLY_SPIKE_CAP',       default=False, cast=bool)
INVOICE_RETURN_REASON_CODE = config('INVOICE_RETURN_REASON_CODE', default='4')  # docnumber2 on a 120 doc
# Write confirmed vendor_item_code → SOFTECH itemssuppliers.suppitemcode (trigger-free
# master data). Default off; enables first-invoice code→item resolution once seeded.
INVOICE_SUPPLIER_ITEM_WRITE_ENABLED = config('INVOICE_SUPPLIER_ITEM_WRITE_ENABLED', default=False, cast=bool)
# Audit PUR-8 (2026-12-16): a purchase also fills the NULL price columns of an existing itemssuppliers link
# (one made by the code learner has none). A new UPDATE in the purchase batch — off until checked on a test copy.
PURCHASE_ITEMSSUPPLIERS_FILL_ENABLED = config('PURCHASE_ITEMSSUPPLIERS_FILL_ENABLED', default=False, cast=bool)

# Kill-switch for the insurance receipt re-price writeback (edits stktrans/stktransm/
# branchesales on HQ + branch so a reprinted receipt matches a re-priced claim).
# HIGHEST-RISK write; keep False until validated live on one receipt. Even when True,
# every apply is per-receipt, confirm-gated, draft-only, and blocked if the branch
# node is unreachable. See docs/architecture/21_SOFTECH_INSURANCE_REPRICE_WRITEBACK.md.
INSURANCE_SOFTECH_WRITE_ENABLED = config('INSURANCE_SOFTECH_WRITE_ENABLED', default=False, cast=bool)
# Insurance receipt LINE edit (replace/omit/add an item) — its own switch, separate from the
# re-price one; OFF until the office dry-run + owner go-live (spec 2026-12-01 §6).
INSURANCE_SOFTECH_LINE_EDIT_ENABLED = config('INSURANCE_SOFTECH_LINE_EDIT_ENABLED', default=False, cast=bool)
# Audit 2026-12-16 INS-2: an insurance edit that changes a receipt's net also moves the contract
# client's personsdata.persondebit on HQ by the same delta (tr_stktransm set it from the original
# docvalue at insert). New SOFTECH write — OFF until checked on a test copy.
INSURANCE_PARTY_BALANCE_SYNC_ENABLED = config('INSURANCE_PARTY_BALANCE_SYNC_ENABLED', default=False, cast=bool)
# Audit 2026-12-16 INS-5: a line-edit replace that changes a line's cost/qty also re-foots the
# receipt's cost total stktransm.docvalue2 (native tr_pos_negsales rule). OFF until test-copy check.
INSURANCE_COST_REFOOT_ENABLED = config('INSURANCE_COST_REFOOT_ENABLED', default=False, cast=bool)

# ── Switches read from .env (same defaults as the code's getattr fallbacks) ─────
# Gift-coupon POS guard (apps/vouchers/coupon_guard.py) — off until verified with the guard-test panel.
COUPON_POS_GUARD_ENABLED          = config('COUPON_POS_GUARD_ENABLED', default=False, cast=bool)
COUPON_GUARD_REQUIRE_ISSUED       = config('COUPON_GUARD_REQUIRE_ISSUED', default=True, cast=bool)
COUPON_GUARD_REQUIRE_OWNER        = config('COUPON_GUARD_REQUIRE_OWNER', default=True, cast=bool)
COUPON_GUARD_REQUIRE_BRANCH_STOCK = config('COUPON_GUARD_REQUIRE_BRANCH_STOCK', default=True, cast=bool)
# WhatsApp refill reminders (apps/followups/refill_reminders.py, doc 26) — sending off by default.
REFILL_REMINDER_SEND_ENABLED = config('REFILL_REMINDER_SEND_ENABLED', default=False, cast=bool)
REFILL_REMINDER_TEMPLATE     = config('REFILL_REMINDER_TEMPLATE', default='refill_reminder')
REFILL_REMINDER_LANGUAGE     = config('REFILL_REMINDER_LANGUAGE', default='ar')
REFILL_REMINDER_DAILY_CAP    = config('REFILL_REMINDER_DAILY_CAP', default=300, cast=int)
# C09 follow-ups nightly (apps/followups/nightly.py): auto-close, stale → missed, generation. Local DB only.
# Off by default: retire the old backlog first (retire_followup_backlog --apply), then switch on.
FOLLOWUPS_NIGHTLY_ENABLED   = config('FOLLOWUPS_NIGHTLY_ENABLED', default=False, cast=bool)  # on after the backlog retirement
FOLLOWUPS_STALE_AFTER_DAYS  = config('FOLLOWUPS_STALE_AFTER_DAYS', default=3, cast=int)
# C08 refill-due call list (apps/followups/refill_due.py) — the "regular buyer" rule; owner questions in the PR.
FOLLOWUPS_REFILL_DUE_MIN_PURCHASES    = config('FOLLOWUPS_REFILL_DUE_MIN_PURCHASES', default=3, cast=int)
FOLLOWUPS_REFILL_DUE_WINDOW_DAYS      = config('FOLLOWUPS_REFILL_DUE_WINDOW_DAYS', default=365, cast=int)
FOLLOWUPS_REFILL_DUE_OVERDUE_DAYS_MIN = config('FOLLOWUPS_REFILL_DUE_OVERDUE_DAYS_MIN', default=0, cast=int)
FOLLOWUPS_REFILL_DUE_CHANNELS         = config('FOLLOWUPS_REFILL_DUE_CHANNELS', default='91,90')   # cash, delivery
FOLLOWUPS_REFILL_DUE_CONSENT          = config('FOLLOWUPS_REFILL_DUE_CONSENT', default='opt_in')  # or not_withdrawn
# Project 4 (doc 34): staff drug assistant, pharmacist-approved counselling sheets, WhatsApp counselling card.
DRUG_ASSISTANT_ENABLED      = config('DRUG_ASSISTANT_ENABLED', default=False, cast=bool)
COUNSELLING_CONTENT_ENABLED = config('COUNSELLING_CONTENT_ENABLED', default=False, cast=bool)
COUNSEL_CARD_SEND_ENABLED   = config('COUNSEL_CARD_SEND_ENABLED', default=False, cast=bool)
COUNSEL_CARD_TEMPLATE       = config('COUNSEL_CARD_TEMPLATE', default='counsel_card')
COUNSEL_CARD_LANGUAGE       = config('COUNSEL_CARD_LANGUAGE', default='ar')
COUNSEL_CARD_DAILY_CAP      = config('COUNSEL_CARD_DAILY_CAP', default=200, cast=int)   # per branch per Cairo day
COUNSEL_CARD_TOKEN_DAYS     = config('COUNSEL_CARD_TOKEN_DAYS', default=90, cast=int)
COUNSEL_CARD_DEDUPE_DAYS    = config('COUNSEL_CARD_DEDUPE_DAYS', default=7, cast=int)
# Keys the phone hash behind counselling opt-outs and the 7-day repeat check. Deliberately NOT
# SECRET_KEY: rotating that must never cancel a customer's opt-out. Set once; never change it.
COUNSEL_PHONE_HASH_KEY      = config('COUNSEL_PHONE_HASH_KEY', default='elrezeiky-counsel-phone-v1')
# بدل الروشتة daily read-only check (apps/sync/tasks._run_replacement_check).
REPLACEMENT_DAILY_CHECK_ENABLED = config('REPLACEMENT_DAILY_CHECK_ENABLED', default=True, cast=bool)
REPLACEMENT_DAILY_CHECK_DAYS    = config('REPLACEMENT_DAILY_CHECK_DAYS', default=60, cast=int)
# B7 customer account state (doc 27): daily HQ vs branch check (read-only) and the branch-copy writer.
CUSTOMER_STATUS_DRIFT_CHECK_ENABLED = config('CUSTOMER_STATUS_DRIFT_CHECK_ENABLED', default=True, cast=bool)
CUSTOMER_BRANCH_COPY_WRITE_ENABLED  = config('CUSTOMER_BRANCH_COPY_WRITE_ENABLED', default=False, cast=bool)
CUSTOMER_BRANCH_COPY_MAX_PER_RUN    = config('CUSTOMER_BRANCH_COPY_MAX_PER_RUN', default=1, cast=int)
CUSTOMER_BRANCH_COPY_BATCH_MAX      = config('CUSTOMER_BRANCH_COPY_BATCH_MAX', default=50, cast=int)
CUSTOMER_BRANCH_COPY_HOLD           = config('CUSTOMER_BRANCH_COPY_HOLD', default='07HD11663')  # never batch-copied
# B7 Option B — points flag off + balance cleared at HQ (apps/customers/points_removal.py). Off by default.
POINTS_REMOVAL_WRITE_ENABLED = config('POINTS_REMOVAL_WRITE_ENABLED', default=False, cast=bool)
POINTS_REMOVAL_BATCH_MAX     = config('POINTS_REMOVAL_BATCH_MAX', default=50, cast=int)
# B7 duplicate-code merge queue (apps/customers/duplicates.py) — weekly READ-ONLY rebuild; review roles
# (maker-checker: the one who marks a pair cannot approve it).
CUSTOMER_MERGE_QUEUE_ENABLED = config('CUSTOMER_MERGE_QUEUE_ENABLED', default=True, cast=bool)

# Tax Invoicing (apps/tax_invoicing, doc 36). Sending to ETA is OFF and goes through writer_allowed.
# Addresses and credentials have no default, so an unconfigured server cannot reach ETA.
TAX_ETA_SUBMIT_ENABLED = config('TAX_ETA_SUBMIT_ENABLED', default=False, cast=bool)
# 'preprod' or 'production' picks ETA's published addresses; the two URLs below override them.
TAX_ETA_ENVIRONMENT = config('TAX_ETA_ENVIRONMENT', default='')
TAX_ETA_API_BASE_URL = config('TAX_ETA_API_BASE_URL', default='')
TAX_ETA_ID_BASE_URL = config('TAX_ETA_ID_BASE_URL', default='')
# PEM with ETA's pre-production root CA (preprod only; trusted for ETA calls, not system-wide).
TAX_ETA_CA_BUNDLE = config('TAX_ETA_CA_BUNDLE', default='')
TAX_ETA_CLIENT_ID = config('TAX_ETA_CLIENT_ID', default='')
TAX_ETA_CLIENT_SECRET = config('TAX_ETA_CLIENT_SECRET', default='')
TAX_SIGNER_CLASS = config('TAX_SIGNER_CLASS', default='apps.tax_invoicing.signing.NotConfiguredSigner')
TAX_RECONCILE_WAIT_MINUTES = config('TAX_RECONCILE_WAIT_MINUTES', default=15, cast=int)
TAX_ERECEIPT_SUBMIT_ENABLED = config('TAX_ERECEIPT_SUBMIT_ENABLED', default=False, cast=bool)
# FRD-15: hold a receipt whose document SOFTECH already has in einv_transm (no second ETA report). Turn OFF if
# SOFTECH turns out to write einv_transm for every document and this holds everything.
TAX_SOFTECH_EINV_HOLD_ENABLED = config('TAX_SOFTECH_EINV_HOLD_ENABLED', default=True, cast=bool)
TAX_ETA_CODING_ENABLED = config('TAX_ETA_CODING_ENABLED', default=False, cast=bool)
TAX_ETA_PRODUCTION_ALLOWED = config('TAX_ETA_PRODUCTION_ALLOWED', default=False, cast=bool)
# Item-code requests to ETA's production system (coding.production_gate), from any server whatever it sends
# invoices to. Independent of TAX_ETA_PRODUCTION_ALLOWED, which also unlocks invoice sending. BATCH_OK lifts the
# first-request rule (one request until ETA approves one). Login: TAX_ETA_PRODUCTION_CLIENT_*, else the reading one.
TAX_ETA_CODING_PRODUCTION_ENABLED = config('TAX_ETA_CODING_PRODUCTION_ENABLED', default=False, cast=bool)
TAX_ETA_CODING_PRODUCTION_BATCH_OK = config('TAX_ETA_CODING_PRODUCTION_BATCH_OK', default=False, cast=bool)
TAX_ETA_PRODUCTION_CLIENT_ID = config('TAX_ETA_PRODUCTION_CLIENT_ID', default='')
TAX_ETA_PRODUCTION_CLIENT_SECRET = config('TAX_ETA_PRODUCTION_CLIENT_SECRET', default='')
TAX_ALLOW_MOCK_SIGNER = config('TAX_ALLOW_MOCK_SIGNER', default=False, cast=bool)
# Nightly AI proposal of a GPC brick for uncoded items (apps/tax_invoicing/gpc_ai.py). Sends item names only.
TAX_GPC_AI_ENABLED = config('TAX_GPC_AI_ENABLED', default=False, cast=bool)
# ETA history mirror: reading each ETA system with its own login (never sends). Production uses an ERP
# registration made for us, never Invoicer's. Each system has its own switch, default off.
TAX_ETA_READ_PREPROD_ENABLED = config('TAX_ETA_READ_PREPROD_ENABLED', default=False, cast=bool)
TAX_ETA_READ_PRODUCTION_ENABLED = config('TAX_ETA_READ_PRODUCTION_ENABLED', default=False, cast=bool)
TAX_ETA_READ_PREPROD_CLIENT_ID = config('TAX_ETA_READ_PREPROD_CLIENT_ID', default='')
TAX_ETA_READ_PREPROD_CLIENT_SECRET = config('TAX_ETA_READ_PREPROD_CLIENT_SECRET', default='')
TAX_ETA_READ_PRODUCTION_CLIENT_ID = config('TAX_ETA_READ_PRODUCTION_CLIENT_ID', default='')
TAX_ETA_READ_PRODUCTION_CLIENT_SECRET = config('TAX_ETA_READ_PRODUCTION_CLIENT_SECRET', default='')
TAX_ETA_HISTORY_START = config('TAX_ETA_HISTORY_START', default='2022-06-01')
# ETA holds e-receipts from 2025 (none before, read on production 2026-11-14).
TAX_ETA_HISTORY_RECEIPTS_START = config('TAX_ETA_HISTORY_RECEIPTS_START', default='2025-01-01')
TAX_SIGNING_AGENT_TOKEN = config('TAX_SIGNING_AGENT_TOKEN', default='')
TAX_SIGNING_CERT_THUMBPRINT = config('TAX_SIGNING_CERT_THUMBPRINT', default='')
TAX_SIGNING_WAIT_SECONDS = config('TAX_SIGNING_WAIT_SECONDS', default=60, cast=int)
# Versions of the owner's bulk EGS sheet (the Invoicer's item-code workbook, S3). Outside MEDIA_ROOT, never served
# by URL, git-ignored; the newest 10 versions' files are kept.
TAX_EGS_SHEET_DIR = config('TAX_EGS_SHEET_DIR', default=BASE_DIR / 'private' / 'egs_sheets', cast=Path)
# The seal PC's agent replaces the Invoicer's live sheet only with this on (S5); off = preview: it downloads and
# checks the version and reports what it would do, writing nothing on the seal PC. Writer flag (config/writers.py).
TAX_EGS_SHEET_AGENT_WRITE_ENABLED = config('TAX_EGS_SHEET_AGENT_WRITE_ENABLED', default=False, cast=bool)
# A test run must NEVER reach ETA, whatever .env says: no address, no login, every send switch off. Tests that
# exercise the ETA path set what they need with override_settings and mocked HTTP.
if _RUNNING_TESTS:
    TAX_ETA_ENVIRONMENT = TAX_ETA_API_BASE_URL = TAX_ETA_ID_BASE_URL = ''
    TAX_ETA_CLIENT_ID = TAX_ETA_CLIENT_SECRET = TAX_ETA_CA_BUNDLE = ''
    TAX_ETA_SUBMIT_ENABLED = TAX_ERECEIPT_SUBMIT_ENABLED = TAX_ETA_CODING_ENABLED = TAX_ETA_PRODUCTION_ALLOWED = False
    TAX_SIGNER_CLASS, TAX_ALLOW_MOCK_SIGNER = 'apps.tax_invoicing.signing.NotConfiguredSigner', False
    TAX_ETA_READ_PREPROD_ENABLED = TAX_ETA_READ_PRODUCTION_ENABLED = TAX_GPC_AI_ENABLED = False
    TAX_EGS_SHEET_AGENT_WRITE_ENABLED = False
    TAX_ETA_READ_PREPROD_CLIENT_ID = TAX_ETA_READ_PREPROD_CLIENT_SECRET = ''
    TAX_ETA_READ_PRODUCTION_CLIENT_ID = TAX_ETA_READ_PRODUCTION_CLIENT_SECRET = ''
    TAX_ETA_CODING_PRODUCTION_ENABLED = TAX_ETA_CODING_PRODUCTION_BATCH_OK = False
    TAX_ETA_PRODUCTION_CLIENT_ID = TAX_ETA_PRODUCTION_CLIENT_SECRET = ''
    TAX_EGS_SHEET_DIR = Path(tempfile.mkdtemp(prefix='elrezeiky_test_egs_sheets_'))   # never the real folder
    atexit.register(shutil.rmtree, TAX_EGS_SHEET_DIR, ignore_errors=True)

# Stock Transactions Audit (apps/stock_audit, doc 32). Read-only stktrans mirror from HQ:
# every 2 h replaces the last 3 docdate days; 03:15 catch-up replaces 7 days and prunes.
STOCK_AUDIT_ENABLED     = config('STOCK_AUDIT_ENABLED', default=True, cast=bool)
STOCK_AUDIT_WINDOW_DAYS = config('STOCK_AUDIT_WINDOW_DAYS', default=365, cast=int)
# Audit 2026-12-16 RD-7 (final review I-4): the Sunday 02:50 45-day sales-history re-read that also DELETES
# mirror invoices SOFTECH no longer returns (CASCADE to lines and offer matches). OFF = the job only logs.
SALES_WIDE_RESYNC_ENABLED = config('SALES_WIDE_RESYNC_ENABLED', default=False, cast=bool)

# Gamification (apps/gamification) — points / levels / badges / rankings, recognition only.
# Scheduler scores today every 30 min and closes yesterday at 00:20. Reads our tables only.
GAMIFICATION_ENABLED = config('GAMIFICATION_ENABLED', default=True, cast=bool)
# Monthly champions: a branch × role group needs this many players to crown a champion;
# branch of the month needs this many active players.
GAMIFICATION_CHAMPION_MIN_PLAYERS = config('GAMIFICATION_CHAMPION_MIN_PLAYERS', default=2, cast=int)
GAMIFICATION_BRANCH_OF_MONTH_MIN_PLAYERS = config('GAMIFICATION_BRANCH_OF_MONTH_MIN_PLAYERS', default=3, cast=int)
# Roles that never compete for a monthly title (management).
# Customer-code (PIC) day: share of a salesperson's sale invoices on a customer code that earns
# pic_capture_day, and the minimum invoices that day for it to count.
GAMIFICATION_PIC_CAPTURE_PCT = config('GAMIFICATION_PIC_CAPTURE_PCT', default=70, cast=int)
GAMIFICATION_PIC_CAPTURE_MIN_INVOICES = config('GAMIFICATION_PIC_CAPTURE_MIN_INVOICES', default=10, cast=int)
# Attendance points (owner decision 2026-11-22): minutes of grace on shift start / end, and how
# many closed days are re-checked on every run while attendance machines upload late.
GAMIFICATION_ATTENDANCE_GRACE_MINUTES = config('GAMIFICATION_ATTENDANCE_GRACE_MINUTES', default=10, cast=int)
GAMIFICATION_ATTENDANCE_LOOKBACK_DAYS = config('GAMIFICATION_ATTENDANCE_LOOKBACK_DAYS', default=3, cast=int)
GAMIFICATION_CHAMPION_EXCLUDED_ROLES = config('GAMIFICATION_CHAMPION_EXCLUDED_ROLES', default='admin,viewer',
                                              cast=lambda v: [r.strip() for r in v.split(',') if r.strip()])
CUSTOMER_MERGE_ROLES         = ['admin', 'supervisor', 'call_center']
# B7 merge part 2 — approved pairs merged at HQ (apps/customers/merge_write.py). Off by default (dry run).
CUSTOMER_MERGE_WRITE_ENABLED = config('CUSTOMER_MERGE_WRITE_ENABLED', default=False, cast=bool)
CUSTOMER_MERGE_BATCH_MAX     = config('CUSTOMER_MERGE_BATCH_MAX', default=20, cast=int)
# SOFTECH screen RPA: the Windows agent may type documents into SOFTECH. Off by default.
RPA_SOFTECH_ENTRY_ENABLED   = config('RPA_SOFTECH_ENTRY_ENABLED', default=False, cast=bool)
RPA_SUPPLIER_PORTAL_ENABLED = config('RPA_SUPPLIER_PORTAL_ENABLED', default=False, cast=bool)

# ── Supplier-invoice save-time validations (replicate SofTech; apps/invoices/validations.py) ──
INVOICE_MAX_COST_INCREASE_PCT = config('INVOICE_MAX_COST_INCREASE_PCT', default=25, cast=float)  # W2 price spike
INVOICE_MAX_COST_DECREASE_PCT = config('INVOICE_MAX_COST_DECREASE_PCT', default=40, cast=float)  # W3 price drop
INVOICE_HIGH_DISCOUNT_PCT     = config('INVOICE_HIGH_DISCOUNT_PCT', default=50, cast=float)       # W6
INVOICE_ENFORCE_CREDIT_LIMIT  = config('INVOICE_ENFORCE_CREDIT_LIMIT', default=True, cast=bool)   # E8

# ── SOFTECH Connector profiles ────────────────────────────────────────────────
# Used by config.sybase.SoftechConnector when profile-specific hosts are set.
# Falls back to SYBASE_HOST / SYBASE_PORT when these are absent.
SOFTECH_PROFILE    = config('SOFTECH_PROFILE', default='prod')
SOFTECH_DEV_HOST   = config('SOFTECH_DEV_HOST', default='')
SOFTECH_DEV_PORT   = config('SOFTECH_DEV_PORT', default='5000')
SOFTECH_TEST_HOST  = config('SOFTECH_TEST_HOST', default='')
SOFTECH_TEST_PORT  = config('SOFTECH_TEST_PORT', default='5000')
SOFTECH_PROD_HOST  = config('SOFTECH_PROD_HOST', default='')
SOFTECH_PROD_PORT  = config('SOFTECH_PROD_PORT', default='5000')

# ── WhatsApp Business Platform ────────────────────────────────────────────────
WHATSAPP_TOKEN           = config('WHATSAPP_TOKEN', default='')
WHATSAPP_PHONE_NUMBER_ID = config('WHATSAPP_PHONE_NUMBER_ID', default='')
WHATSAPP_APP_SECRET      = config('WHATSAPP_APP_SECRET', default='')
WHATSAPP_VERIFY_TOKEN    = config('WHATSAPP_VERIFY_TOKEN', default='')
WHATSAPP_API_VERSION     = config('WHATSAPP_API_VERSION', default='v19.0')
# P-05: campaigns go out only with a Meta-approved template (free text is delivered only inside a customer's
# 24-hour window). On by default; campaign free text outside the window is skipped, never retried.
CAMPAIGN_TEMPLATES_ONLY  = config('CAMPAIGN_TEMPLATES_ONLY', default=True, cast=bool)
# Delivery checker (apps/whatsapp/delivery.py): daily read-only report of OTPs / portal links that did not arrive.
MESSAGE_DELIVERY_CHECK_ENABLED = config('MESSAGE_DELIVERY_CHECK_ENABLED', default=True, cast=bool)

# ── SMS (core/sms.py) — off until an SMS company is chosen; 'http' = any HTTP gateway ─────────
SMS_PROVIDER          = config('SMS_PROVIDER', default='')
SMS_SENDER            = config('SMS_SENDER', default='')
SMS_HTTP_URL          = config('SMS_HTTP_URL', default='')
SMS_HTTP_METHOD       = config('SMS_HTTP_METHOD', default='POST')
SMS_HTTP_FORMAT       = config('SMS_HTTP_FORMAT', default='json')
SMS_HTTP_PARAMS       = config('SMS_HTTP_PARAMS', default='{"to": "{to}", "message": "{message}", "sender": "{sender}"}')
SMS_HTTP_HEADERS      = config('SMS_HTTP_HEADERS', default='{}')
SMS_HTTP_SUCCESS_TEXT = config('SMS_HTTP_SUCCESS_TEXT', default='')

# ── Omni (CEP) ────────────────────────────────────────────────────────────────
# Fernet key for ChannelAccount credential encryption (doc 15 §2.6).
# Generate: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# Falls back to a SECRET_KEY-derived key when empty (dev only).
OMNI_CREDENTIALS_KEY     = config('OMNI_CREDENTIALS_KEY', default='')
# Meta Graph webhook (Messenger + Instagram share one endpoint — doc 15 Phase 3)
META_GRAPH_VERIFY_TOKEN  = config('META_GRAPH_VERIFY_TOKEN', default='')
META_GRAPH_APP_SECRET    = config('META_GRAPH_APP_SECRET', default='')

# ── Issabel PBX / Asterisk AMI ────────────────────────────────────────────────
# Supervisor ChanSpy (listen/whisper) — doc 15 Phase 2
AMI_SPY_CONTEXT  = config('AMI_SPY_CONTEXT', default='from-internal')
AMI_CHANNEL_TECH = config('AMI_CHANNEL_TECH', default='SIP')
# Call recordings: local mount of the Asterisk monitor dir, and/or an HTTP
# base URL where Issabel serves recordings. Either enables timeline playback.
PBX_RECORDINGS_DIR      = config('PBX_RECORDINGS_DIR', default='')
PBX_RECORDINGS_URL_BASE = config('PBX_RECORDINGS_URL_BASE', default='')
AMI_HOST   = config('AMI_HOST', default='127.0.0.1')
AMI_PORT   = config('AMI_PORT', default=5038, cast=int)
AMI_USER   = config('AMI_USER', default='')
AMI_SECRET = config('AMI_SECRET', default='')
AMI_DIAL_CONTEXT = config('AMI_DIAL_CONTEXT', default='')
# Browser phone (WebRTC over Issabel's WSS). Empty URL = feature off.
PBX_WEBRTC_WSS_URL    = config('PBX_WEBRTC_WSS_URL', default='')
PBX_WEBRTC_SIP_DOMAIN = config('PBX_WEBRTC_SIP_DOMAIN', default='')
# Recordings over SFTP (read-only download of single files from the monitor dir)
PBX_RECORDINGS_ROOT          = config('PBX_RECORDINGS_ROOT', default='/var/spool/asterisk/monitor')
PBX_RECORDINGS_SFTP_HOST     = config('PBX_RECORDINGS_SFTP_HOST', default='')
PBX_RECORDINGS_SFTP_PORT     = config('PBX_RECORDINGS_SFTP_PORT', default=22, cast=int)
PBX_RECORDINGS_SFTP_USER     = config('PBX_RECORDINGS_SFTP_USER', default='')
PBX_RECORDINGS_SFTP_PASSWORD = config('PBX_RECORDINGS_SFTP_PASSWORD', default='')
PBX_RECORDINGS_SFTP_KEY_FILE = config('PBX_RECORDINGS_SFTP_KEY_FILE', default='')

# ── Call transcription ────────────────────────────────────────────────────────
CALLCENTER_AUTO_TRANSCRIBE             = config('CALLCENTER_AUTO_TRANSCRIBE', default=False, cast=bool)
CALLCENTER_AUTO_TRANSCRIBE_MIN_SECONDS = config('CALLCENTER_AUTO_TRANSCRIBE_MIN_SECONDS', default=20, cast=int)
WHISPER_ENABLED     = config('WHISPER_ENABLED', default=False, cast=bool)
# False on a machine that only queues (the VPS); the transcribing machine runs
# `manage.py run_whisper_queue` from its own nightly task instead of the scheduler.
WHISPER_LAUNCH_RUNNER = config('WHISPER_LAUNCH_RUNNER', default=True, cast=bool)
WHISPER_MIN_SECONDS = config('WHISPER_MIN_SECONDS', default=20, cast=int)
WHISPER_MODEL_DIR   = config('WHISPER_MODEL_DIR', default='')
WHISPER_EXTRA_TERMS = [t.strip() for t in config('WHISPER_EXTRA_TERMS', default='').split(',') if t.strip()]

# ── Frontend base URL ─────────────────────────────────────────────────────────
FRONTEND_BASE_URL = config('FRONTEND_BASE_URL', default='https://app.elrezeiky.com')

# ── Web Push (VAPID) ──────────────────────────────────────────────────────────
# Powers browser push notifications so the in-app bell stays "alive" when the
# tab/app is closed. Generate a key pair once with:
#   python -c "from py_vapid import Vapid01; v=Vapid01(); v.generate_keys(); \
#       import base64; \
#       print('PUBLIC ', base64.urlsafe_b64encode(v.public_key.public_bytes(... )))"
# or the simpler `vapid --gen` / web-push CLI. Both keys are base64url strings.
# Leave empty to disable Web Push entirely (send_web_push() then no-ops).
# NOTE: iOS delivers Web Push only to an INSTALLED PWA (Safari 16.4+).
WEBPUSH_VAPID_PUBLIC_KEY  = config('WEBPUSH_VAPID_PUBLIC_KEY',  default='')
WEBPUSH_VAPID_PRIVATE_KEY = config('WEBPUSH_VAPID_PRIVATE_KEY', default='')
WEBPUSH_VAPID_ADMIN_EMAIL = config('WEBPUSH_VAPID_ADMIN_EMAIL', default='')

# ── Scheduler ─────────────────────────────────────────────────────────────────
# True  → the web process auto-starts APScheduler (legacy single-process mode).
# False → run it separately via `python manage.py run_scheduler`.
# Either way the scheduler writes a heartbeat that /api/sync/scheduler-status/
# reports, so the UI can warn if jobs aren't running.
SCHEDULER_AUTOSTART = config('SCHEDULER_AUTOSTART', default=False, cast=bool)

# ── AI Enrichment — Multi-provider fallback chain ─────────────────────────────
# The enrichment pipeline tries providers in order; first non-empty result wins.
# Configure keys in your .env file (or environment variables).
#
# Provider 1 — Gemini primary account (https://aistudio.google.com/)
GEMINI_API_KEY = config('GEMINI_API_KEY',  default='')
GEMINI_MODEL   = config('GEMINI_MODEL',    default='gemini-2.5-flash')
# In-house fine-tuned OCR model (P3): a directory of a saved Donut/VisionEncoderDecoder
# model. Empty = no in-house engine (run_engines skips it). Set after training on a GPU box.
INHOUSE_OCR_MODEL_DIR = config('INHOUSE_OCR_MODEL_DIR', default='')
GEMINI_RPM     = config('GEMINI_RPM',      default=10, cast=float)   # free tier: 10 RPM
#
# Provider 2 — Gemini secondary account (second Google account / Gemini Pro)
GEMINI_API_KEY_2 = config('GEMINI_API_KEY_2', default='')
GEMINI_MODEL_2   = config('GEMINI_MODEL_2',   default='gemini-2.5-flash')
#
# Mistral vision OCR (paid; never hits the Gemini free-tier daily cap). Registered
# as the 'mistral' engine; active only when this key is set + `mistralai` installed.
MISTRAL_API_KEY  = config('MISTRAL_API_KEY',  default='')
MISTRAL_OCR_MODEL = config('MISTRAL_OCR_MODEL', default='pixtral-12b-latest')
#
# Generic self-hosted / OpenAI-compatible VLM OCR endpoint. Point this at a served
# vision model (PaddleOCR-VL, Qwen2.5-VL, Nanonets-OCR2, …) via vLLM / Ollama / HF
# TGI / any /v1/chat/completions server, and it registers as the 'vlm' engine for
# A/B in the benchmark (--engine vlm). Empty URL = engine disabled.
VLM_OCR_URL      = config('VLM_OCR_URL',   default='')     # e.g. http://gpu-box:8000/v1/chat/completions
VLM_OCR_MODEL    = config('VLM_OCR_MODEL', default='')     # the served model id
VLM_OCR_KEY      = config('VLM_OCR_KEY',   default='')     # bearer token if the server needs one
#
# PaddleOCR box sidecar — PaddlePaddle has NO Python 3.14 wheel, so PaddleOCR
# PP-OCRv5 runs in a SEPARATE Python ≤3.12 venv as a tiny local HTTP server
# (see ocr_sidecar/). Set this URL and the `paddleocr` engine reads boxes from it
# and feeds them through the SAME band/template pipeline as Tesseract. Empty = the
# in-process paddleocr is used instead (only works where paddlepaddle is installable).
PADDLE_OCR_URL   = config('PADDLE_OCR_URL', default='')     # e.g. http://127.0.0.1:8077/boxes
#
# Provider 3 — OpenAI fallback (https://platform.openai.com/api-keys)
OPENAI_API_KEY = config('OPENAI_API_KEY', default='')
OPENAI_MODEL   = config('OPENAI_MODEL',   default='gpt-4o-mini')
OPENAI_RPM     = config('OPENAI_RPM',     default=3, cast=float)    # free tier: 3 RPM


MIDDLEWARE += [
    'core.middleware.db_cleanup.CloseConnectionsMiddleware',
    # Stores current StaffProfile in thread-local for serializer audit helpers
    'apps.users.middleware.CurrentUserMiddleware',
    # N1: request.access (network zone/site + role); files SOFTECH load by network (log only)
    'apps.access.middleware.AccessContextMiddleware',
    # N6: anonymous allow-list for /api/ (apps/access/public_paths.py); mode PUBLIC_API_ENFORCEMENT
    'apps.access.public_middleware.PublicApiMiddleware',
    # Server-side RoleModuleAccess check for /api/<module>/ (see core/middleware/module_access.py)
    'core.middleware.module_access.ModuleAccessMiddleware',
    # Zone policy (N3): narrows by access zone; mode NETWORK_POLICY_ENFORCEMENT off/log/enforce
    'apps.access.policy_middleware.ZonePolicyMiddleware',
    # N5: every export gets an export_taken audit row + X-ElR-Export-Id; xlsx/docx stamped
    'apps.access.export_middleware.ExportAuditMiddleware',
    # P-56: log API requests slower than SLOW_REQUEST_MS (route pattern only) for /sync
    'apps.sync.middleware.SlowRequestMiddleware',
    # Audit FE-1: X-Idempotency-Key on the /m offline-queue POSTs — a replayed write lands once
    'core.middleware.idempotency.IdempotencyKeyMiddleware',
]
# N6: off / log / enforce - anonymous requests to /api/ paths not in apps/access/public_paths.py
PUBLIC_API_ENFORCEMENT = config('PUBLIC_API_ENFORCEMENT', default='log')
# N6: self-hosted public-form guard (core/public_guard.py) - proof of work, fill time, per-phone cap
PUBLIC_POW_TTL_SECONDS  = config('PUBLIC_POW_TTL_SECONDS', default=600, cast=int)
PUBLIC_POW_DIFFICULTY   = config('PUBLIC_POW_DIFFICULTY', default=16, cast=int)   # leading zero bits
PUBLIC_MIN_FILL_SECONDS = config('PUBLIC_MIN_FILL_SECONDS', default=3, cast=int)
PUBLIC_PHONE_DAILY_MAX  = config('PUBLIC_PHONE_DAILY_MAX', default=3, cast=int)   # portal sign-in link, per phone, Cairo day
PUBLIC_NOTIFY_DAILY_MAX = config('PUBLIC_NOTIFY_DAILY_MAX', default=10, cast=int)  # /notify (shelf QR), per phone, Cairo day
SLOW_REQUEST_MS = config('SLOW_REQUEST_MS', default=1000, cast=int)
# SOFTECH delta sync (doc 40 §3.2), read-side switches: off | shadow (on is not built yet: it needs 7 days
# of SHADOW with 0 misses and the owner's sign-off, S2). off = today's full read only. shadow = the full read
# still writes; a small "changed since the watermark" read runs too and is only compared (apps/sync/delta.py).
SYNC_DELTA_STOCK = config('SYNC_DELTA_STOCK', default='off')
# Customers (doc 40 §4.2): off | shadow | on. shadow = the hourly full customer read still writes; three small reads
# (localcustomers by table_dumped, by trans_time; personphones by modif_lastupdate) run too and are only compared.
# on = the small reads write, with one full read a day (first slow run after 04:00). `on` needs the owner's
# sign-off (S2).
SYNC_DELTA_CUSTOMERS = config('SYNC_DELTA_CUSTOMERS', default='off')
# Performance Stage 2 (design §10): statement timeout for WEB requests only (request threads of
# the Daphne processes, both the default and audit_log connections). The scheduler, management
# commands and background threads (PIC export, OCR) never get it. Ships OFF; switch on only after
# the long work has moved out of web requests (Stages 3-4).
WEB_STATEMENT_TIMEOUT_ENABLED = config('WEB_STATEMENT_TIMEOUT_ENABLED', default=False, cast=bool)
WEB_STATEMENT_TIMEOUT_MS = config('WEB_STATEMENT_TIMEOUT_MS', default=30000, cast=int)
# Performance Stage 4: who builds export files. 'service' = the elrezeiky-jobs unit
# (manage.py run_export_jobs) claims them; set it for the web processes ONLY once that unit is
# installed and running. Anything else (dev, office) = a thread in the web process, as before.
# Exports that read SOFTECH live always use the thread (design §10).
EXPORT_JOBS_RUNNER = config('EXPORT_JOBS_RUNNER', default='thread')
# N5: Excel / Word exports up to this size get the who/when/where stamp (larger: audit only)
EXPORT_STAMP_MAX_BYTES = 20 * 1024 * 1024
# P-58: capture GS1 DataMatrix pack codes on receive / sale (apps/trace). OFF until EDA
# guideline 804/2025 is read and branches have 2D scanners. Reports nothing to EDA.
TRACK_TRACE_ENABLED = config('TRACK_TRACE_ENABLED', default=False, cast=bool)

# off | log | enforce — roll out as: log in production, clean up the matrix until the
# "elrezeiky.rbac" log is quiet, then enforce. The test runner defaults to off so
# existing endpoint tests keep exercising view-level permissions only.
RBAC_ENFORCEMENT = config('RBAC_ENFORCEMENT', default='off' if _RUNNING_TESTS else 'log')
# Seconds the role matrix is cached per process; 0 under tests so no test sees another's rows.
RBAC_GRANTS_TTL = config('RBAC_GRANTS_TTL', default=0 if _RUNNING_TESTS else 60, cast=float)
# Roles the matrix is ENFORCED for even while RBAC_ENFORCEMENT=log (not when off): roles created
# after the matrix review, with no legacy screens to observe — Finance GL's accountant (owner ruling).
# Comma list in the env; core.middleware.module_access.enforced_roles() reads it as a frozenset.
RBAC_ENFORCED_ROLES = config('RBAC_ENFORCED_ROLES', default='accountant')

# Phone alerts + morning brief: outward WhatsApp sending is OFF unless switched on.
# Off => every step still runs and records PhoneAlertAttempt(result='dry_run').
PHONE_ALERTS_SEND_ENABLED = config('PHONE_ALERTS_SEND_ENABLED', default=False, cast=bool)
MORNING_BRIEF_SEND_ENABLED = config('MORNING_BRIEF_SEND_ENABLED', default=False, cast=bool)
# Round 2, R5 (owner question 6): at most 1 automatic message per recipient per type per this many
# seconds — phone alerts, call-back alerts, morning brief, insights texts, counselling cards.
SEND_MIN_INTERVAL_SECONDS = config('SEND_MIN_INTERVAL_SECONDS', default=600, cast=int)
