from django.urls import path

from . import views

app_name = "wallets"

urlpatterns = [
    path("wallet/", views.index, name="index"),
    path("wallet/challenge/", views.challenge, name="challenge"),
    path("wallet/verify/", views.verify, name="verify"),
    path("wallet/<int:pk>/disconnect/", views.disconnect, name="disconnect"),
]
