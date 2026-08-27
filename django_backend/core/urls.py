from django.shortcuts import render
from django.urls import path
from django.contrib.auth.decorators import login_required
from .views import (
    landing_view, login_view, register_view, logout_view,
    api_login, api_register, api_me
)

@login_required(login_url='login')
def upload_page(request):
    return render(request, "upload.html")

urlpatterns = [
    # Landing page
    path("", landing_view, name="landing"),
    # Browser URLs
    path("login/", login_view, name="login"),
    path("register/", register_view, name="register"),
    path("logout/", logout_view, name="logout"),
    path("upload/", upload_page, name="upload_page"),

    # API URLs
    path("api/v1/auth/login/", api_login, name="api_login"),
    path("api/v1/auth/register/", api_register, name="api_register"),
    path("api/v1/auth/me/", api_me, name="api_me"),
]