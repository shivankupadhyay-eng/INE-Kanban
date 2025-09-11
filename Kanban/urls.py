from django.urls import path,include
from rest_framework.routers import DefaultRouter
from .views import BoardViewSet, ColumnViewSet, CardViewSet, AuditLogListView,GetOrCreateUserAPIView, NotificationListView

router = DefaultRouter()
router.register('boards', BoardViewSet, basename='board')
router.register('columns', ColumnViewSet, basename='column')
router.register('cards', CardViewSet, basename='card')

urlpatterns = [
    path('', include(router.urls)),
    path('auth/', GetOrCreateUserAPIView.as_view(), name='get_or_create_user'),
    path('boards/<int:board_id>/logs/', AuditLogListView.as_view(), name='audit-log-list'),
    path("notifications/", NotificationListView.as_view(), name="notifications"),
]
