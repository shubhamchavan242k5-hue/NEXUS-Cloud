"""
WSGI config for django_backend project.
"""
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "django_backend.settings_production")
application = get_wsgi_application()
