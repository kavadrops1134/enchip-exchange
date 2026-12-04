from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("buy/", views.shop, name="shop"),
    path("buy/<str:sku>/checkout/", views.checkout, name="checkout"),
    path("orders/<uuid:ref>/", views.order_detail, name="order"),
    path("payments/stripe/webhook/", views.stripe_webhook, name="stripe_webhook"),
]
