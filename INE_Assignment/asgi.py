import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
import Kanban.routing

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "INE_Assignment.settings")

application = ProtocolTypeRouter({
    "http": get_asgi_application(),
    "websocket": AuthMiddlewareStack(
        URLRouter(
            Kanban.routing.websocket_urlpatterns
        )
    ),
})
