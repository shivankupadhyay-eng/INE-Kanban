import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
import Kanban.routing
from Kanban.middleware import JWTAuthMiddleware  # Import your middleware
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "INE_Assignment.settings")

django.setup()

application = ProtocolTypeRouter({
    "http": get_asgi_application(),
    "websocket": JWTAuthMiddleware(
        URLRouter(
            Kanban.routing.websocket_urlpatterns
        )
    ),
})
