from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib import messages

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken

from .serializers import RegisterSerializer, UserSerializer

# --- HTML VIEWS ---
def landing_view(request):
    """Landing page: show if not logged in, redirect to dashboard if logged in."""
    if request.user.is_authenticated:
        return redirect("/dashboard/")
    return render(request, "landing.html")

def login_view(request):
    if request.method == "POST":
        u, p = request.POST.get("username"), request.POST.get("password")
        user = authenticate(request, username=u, password=p)
        if user:
            login(request, user)
            return redirect("/dashboard/")
        messages.error(request, "Invalid credentials")
    return render(request, "login.html")

def login_view_redirect(request):
    """Alias: redirect /login/ to /login/ but with error support"""
    if request.method == "POST":
        u, p = request.POST.get("username"), request.POST.get("password")
        user = authenticate(request, username=u, password=p)
        if user:
            login(request, user)
            return redirect("/dashboard/")
        return render(request, "login.html", {"error": "Invalid username or password"})
    return render(request, "login.html")

def register_view(request):
    if request.method == "POST":
        u, e, p = request.POST.get("username"), request.POST.get("email"), request.POST.get("password")
        if User.objects.filter(username=u).exists():
            messages.error(request, "User exists")
        else:
            User.objects.create_user(username=u, email=e, password=p)
            return redirect("/login/")
    return render(request, "register.html")

def logout_view(request):
    logout(request)
    return redirect("/")

# --- REST API FOR CLIENT ---
@api_view(['POST'])
@permission_classes([AllowAny])
def api_register(request):
    # CLIENT se password aur password2 dono chahiye
    data = request.data.copy()
    if 'password' in data and 'password2' not in data:
        data['password2'] = data['password']
        
    serializer = RegisterSerializer(data=data)
    if serializer.is_valid():
        user = serializer.save()
        refresh = RefreshToken.for_user(user)
        return Response({
            "tokens": {
                "refresh": str(refresh),
                "access": str(refresh.access_token),
            }
        }, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@api_view(['POST'])
@permission_classes([AllowAny])
def api_login(request):
    username = request.data.get("username")
    password = request.data.get("password")
    user = authenticate(username=username, password=password)
    if user:
        refresh = RefreshToken.for_user(user)
        return Response({
            "tokens": {
                "refresh": str(refresh),
                "access": str(refresh.access_token),
            }
        })
    return Response({"error": "Invalid Credentials"}, status=status.HTTP_401_UNAUTHORIZED)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_me(request):
    return Response({"username": request.user.username})