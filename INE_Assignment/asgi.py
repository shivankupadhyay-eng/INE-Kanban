import os
import django
from django.core.asgi import get_asgi_application

# Set up Django settings and get the ASGI application
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "INE_Assignment.settings")
django.setup()  # This must be called before any model imports

# Now, import your application-specific routing and middleware
from channels.routing import ProtocolTypeRouter, URLRouter
from Kanban import routing
from Kanban.middleware import JWTAuthMiddleware 

# The rest of your code remains the same
application = ProtocolTypeRouter({
    "http": get_asgi_application(),
    "websocket": JWTAuthMiddleware(
        URLRouter(
            routing.websocket_urlpatterns
        )
    ),
})
