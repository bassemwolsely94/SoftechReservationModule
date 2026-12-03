from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .route_views import TransferRouteView
from .views import TransferRequestViewSet

router = DefaultRouter()
router.register(r'', TransferRequestViewSet, basename='transfer')

# routes/ before the router: its detail pattern would swallow 'routes'
urlpatterns = [
    path('routes/', TransferRouteView.as_view(), name='transfer-routes'),
    path('', include(router.urls)),
]
