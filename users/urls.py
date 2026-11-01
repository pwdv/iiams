from rest_framework.routers import DefaultRouter

from .views import AuditLogViewSet, DepartmentViewSet, UserViewSet

router = DefaultRouter()
router.register('accounts', UserViewSet)
router.register('departments', DepartmentViewSet)
router.register('audit-log', AuditLogViewSet)

urlpatterns = router.urls
