# django_backend/urls.py

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

# django_backend/urls.py
urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("django_backend.core.urls")),
    path("", include("django_backend.dashboard.urls")), # Dashboard urls
    path("api/v1/files/", include("django_backend.files.urls")),
    path("api/v1/cluster/", include("django_backend.cluster.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)