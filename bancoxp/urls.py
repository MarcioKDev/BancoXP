from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from operacoes import views


urlpatterns = [
    path("", views.painel, name="painel"),
    path("lancamentos/revisar/", views.revisar, name="revisar"),
    path("lancamentos/confirmar/", views.confirmar, name="confirmar"),
    path(
        "entrar/",
        LoginView.as_view(template_name="operacoes/login.html"),
        name="login",
    ),
    path("sair/", LogoutView.as_view(), name="logout"),
]
