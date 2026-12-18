from django.conf import settings
from django.contrib import admin
from django.urls import path, include, re_path

from apps.export_jobs import views as export_job_views
from core.csp import csp_report
from core.media import serve_media

urlpatterns = [
    path('api/auth/',  include('apps.users.auth_urls')),
    path('api/users/', include('apps.users.management_urls')),
    path('api/reservations/', include('apps.reservations.urls')),
    path('api/customers/', include('apps.customers.urls')),
    path('api/items/', include('apps.catalog.urls')),
    path('api/search/', include('apps.catalog.search_urls')),   # unified universal search
    path('api/branches/', include('apps.branches.urls')),
    path('api/sync/', include('apps.sync.urls')),
    path('api/softech-parallel/', include('apps.softech_parallel.urls')),
    path('api/dashboard/', include('apps.dashboard.urls')),
    path('api/notifications/', include('apps.notifications.urls')),
    path('api/transfers/', include('apps.transfers.urls')),
    path('api/transits/', include('apps.transits.urls')),
    path('api/demand/', include('apps.demand.urls')),
    path('api/chronic/', include('apps.chronic.urls')),
    path('api/composition/', include('apps.composition.urls')),
    path('api/counselling/', include('apps.counselling.urls')),
    path('api/data-health/', include('apps.data_lifecycle.urls')),
    path('api/rpa/', include('apps.rpa.urls')),   # روبوت الإدخال; RBAC module rpa
    path('api/crews/', include('apps.crews.urls')),   # الأطقم; RBAC module crews (view / edit)
    path('api/marketplace/', include('apps.marketplace.urls')),   # doc 38 channels; flag + RBAC marketplace; webhooks own gate
    path('api/followups/', include('apps.followups.urls')),
    path('api/callcenter/', include('apps.callcenter.urls')),
    path('api/audit/',     include('apps.audit.urls')),
    path('api/config/',      include('apps.config.urls')),
    path('api/stockcount/',  include('apps.stockcount.urls')),
    path('api/shortage/',    include('apps.shortage.urls')),
    path('api/supply/',      include('apps.supply.urls')),
    path('api/replacement/', include('apps.replacement.urls')),
    path('api/vouchers/',    include('apps.vouchers.urls')),
    path('api/invoices/',    include('apps.invoices.urls')),
    path('api/incentives/', include('apps.incentives.urls')),
    path('api/insurance/', include('apps.insurance.urls')),
    path('api/commerce/', include('apps.commerce.urls')),
    path('api/purchasing/', include('apps.purchasing.urls')),
    path('api/delivery/payouts/', include('apps.rider_payouts.urls')),   # C22 rider payout ledger (module delivery)
    path('api/delivery/',  include('apps.delivery.urls')),
    path('api/payments/',  include('apps.payments.urls')),
    path('api/analytics/', include('apps.analytics.urls')),
    path('api/tasks/',        include('apps.tasks.urls')),
    path('api/procurement/',  include('apps.procurement.urls')),
    path('api/products/',     include('apps.product_experience.urls')),
    path('api/finance/',         include('apps.finance.urls')),
    path('api/recommendations/', include('apps.recommendations.urls')),
    path('api/campaigns/',       include('apps.campaigns.urls')),
    path('api/cheques/',         include('apps.cheques.urls')),
    path('api/enrichment/',      include('apps.enrichment.urls')),
    path('api/images/',          include('apps.images.urls')),
    path('api/pricing-approvals/', include('apps.discount_approvals.urls')),
    path('api/pos-orders/',        include('apps.pos_orders.urls')),
    path('api/approvals/',         include('apps.approvals.urls')),
    path('api/batches/',           include('apps.batches.urls')),
    path('api/hr/',          include('apps.hr.urls')),
    path('api/forecasting/', include('apps.forecasting.urls')),
    path('api/insights/', include('apps.insights.urls')),
    path('api/whatsapp/',   include('apps.whatsapp.urls')),
    path('api/omni/',       include('apps.omni.urls')),
    path('api/social/',     include('apps.social.urls')),
    path('api/loyalty/',    include('apps.loyalty.urls')),
    path('api/offers/',     include('apps.offers.urls')),   # Phase 3 offers engine (eval only; no SOFTECH write)
    path('api/vision/',     include('apps.vision.urls')),   # In-house OCR corpus (Phase 1)
    path('api/referral/',   include('apps.referral.urls')),
    path('api/pbx/',        include('apps.pbx.urls')),
    path('api/qa/',         include('apps.qa.urls')),
    path('api/personal/',   include('apps.personal.urls')),
    path('api/csp-report/', csp_report),                     # CSP report-only collector (Batch 6, W-9)
    path('api/help/',       include('apps.help.urls')),     # in-app help; edits gated by help/edit
    path('api/gamification/', include('apps.gamification.urls')),  # own data open; reports/config gated by gamification/*
    path('api/access/', include('apps.access.urls')),                # security N1 — network badge + trusted networks
    path('api/tax-invoicing/', include('apps.tax_invoicing.urls')),   # doc 36 — RBAC tax_invoicing
    path('api/stock-audit/', include('apps.stock_audit.urls')),
    path('api/hr-attendance/', include('apps.hr.attendance.urls')),   # gated in apps/hr/attendance/access.py
    path('api/pic-analytics/', include('apps.pic_analytics.urls')),   # doc 33 — gated in apps/pic_analytics/access.py
    path('api/bi/', include('apps.bi.urls')),                         # owner BI — RBAC bi + named grant (apps/bi/access.py)
    path('api/export-jobs/', include('apps.export_jobs.urls')),       # Stage 4 — own job only, kind's permission re-checked
    path('api/usage-print/', include('apps.usage_print.urls')),       # Project 5 — flag + RBAC in apps/usage_print/access.py
    path('api/trace/', include('apps.trace.urls')),          # P-58 — dormant; parse/ is admin-only     # doc 32 — gated in apps/stock_audit/access.py
    # Customer-facing self-service portal (external; magic-link auth, customer-scoped)
    path('api/portal/',     include('apps.portal.urls')),
    # N6: deliberately anonymous surface (public-form challenge); listed in apps/access/public_paths.py
    path('api/public/',     include('apps.access.public_urls')),
    # Uploads: signature-checked (core/storage.py, core/media.py) in every mode,
    # not just DEBUG — protected files need a signed, unexpired URL.
    path('media/<path:path>', serve_media, name='media'),
    # Stage 4: start a whitelisted export as a background job — its own path + jobs/. LAST, so every
    # app's own route (pic-analytics, purchasing export/jobs/) wins; anything not whitelisted is a 404.
    # `rest` = the export's own path under /api/ (ends with '/'). The security sweeps cannot render a
    # pattern without a concrete path, so they skip it; apps/tests/test_export_jobs_views.py covers it
    # (no grant -> 403, not whitelisted -> 404, module gate of the export's own prefix).
    re_path(r'^api/(?P<rest>(?:[\w.-]+/)+)jobs/$', export_job_views.start_view_export, name='export-job-start'),
]

# N0/H9: Django admin has no 2FA, so it is mounted only when DJANGO_ADMIN_ENABLED (default: off — SEC-4).
# In production leave it off; turn it on for a maintenance window only.
if settings.DJANGO_ADMIN_ENABLED:
    urlpatterns.insert(0, path('admin/', admin.site.urls))
