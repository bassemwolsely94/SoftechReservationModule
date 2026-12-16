from django.urls import path

from . import views

urlpatterns = [
    path('gates/', views.gate_list),
    path('gates/switch/', views.gate_switch),
    path('parity-cases/', views.parity_case_list),
]
