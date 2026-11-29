from django.urls import path

from . import views

urlpatterns = [
    path('access/', views.access_info),
    path('grants/', views.grants),
    path('grants/<int:pk>/revoke/', views.grant_revoke),
]
