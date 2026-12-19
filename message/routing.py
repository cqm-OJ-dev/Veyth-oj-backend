from django.urls import path

from .consumers import APIWebSocketConsumer

websocket_urlpatterns = [
    path('ws/api/', APIWebSocketConsumer.as_asgi()),
]
