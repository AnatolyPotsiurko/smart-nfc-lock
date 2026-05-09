from django.contrib.auth import views as auth_views
from django.urls import path

from .views import access_api, dashboard, signup

urlpatterns = [
    path("", dashboard, name="dashboard"),
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="myApp/login.html"),
        name="login",
    ),
    path("signup/", signup, name="signup"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("api/access-check/", access_api, name="access-api"),
]
