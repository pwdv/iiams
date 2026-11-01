"""Root URL configuration for the IIAMS project."""

from django.contrib import admin
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordChangeDoneView,
    PasswordChangeView,
)
from django.urls import include, path, reverse_lazy

urlpatterns = [
    path('admin/', admin.site.urls),
    path('login/', LoginView.as_view(template_name='dashboard/login.html'), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path(
        'account/password/',
        PasswordChangeView.as_view(
            template_name='dashboard/password_change.html',
            success_url=reverse_lazy('password_change_done'),
        ),
        name='password_change',
    ),
    path(
        'account/password/done/',
        PasswordChangeDoneView.as_view(template_name='dashboard/password_change_done.html'),
        name='password_change_done',
    ),
    path('api/users/', include('users.urls')),
    path('api/assets/', include('assets.urls')),
    path('api/inventory/', include('inventory.urls')),
    path('api/maintenance/', include('maintenance.urls')),
    path('api/procurement/', include('procurement.urls')),
    path('api/simulation/', include('simulation.urls')),
    path('', include('dashboard.urls')),
]
