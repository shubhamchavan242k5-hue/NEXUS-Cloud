from django.urls import path
from .views import (
    login_view, register_view, logout_view,
    api_login, api_register, api_me
)

urlpatterns = [
    # Browser URLs
    path("login/", login_view, name="login"),
    path("register/", register_view, name="register"),
    path("logout/", logout_view, name="logout"),

    # API URLs (Client yahan connect karta hai)
    path("api/v1/auth/login/", api_login, name="api_login"),
    path("api/v1/auth/register/", api_register, name="api_register"),
    path("api/v1/auth/me/", api_me, name="api_me"),
]