from django.urls import path

from . import views

urlpatterns = [
    path('access/', views.access_info),
    path('grants/', views.grants),
    path('grants/<int:pk>/revoke/', views.grant_revoke),
    path('lines/', views.lines),
    path('lines/<int:pk>/', views.line_detail),
    path('actuals/', views.actuals_grid),
    path('actuals/export/', views.actuals_export),
    path('official/', views.official_figures),
    path('official/template/', views.official_template),
    path('official/upload/', views.official_upload),
    path('official/balance/', views.official_balance),
    path('topups/', views.topups),
    path('topups/<int:pk>/', views.topup_detail),
    path('branch-history/', views.branch_history),
    path('branch-history/<int:pk>/', views.branch_history_detail),
    path('recon/', views.recon_rows),
    path('recon/<int:year>/<slug:line_code>/note/', views.recon_note),
    path('backfill/', views.backfill),
    path('reference-plans/', views.reference_plans),
]
