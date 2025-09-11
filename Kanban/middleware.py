# middleware.py
from channels.middleware import BaseMiddleware
from channels.db import database_sync_to_async
from django.contrib.auth.models import AnonymousUser
import jwt
from django.conf import settings
from .models import CustomUser
import logging

logger = logging.getLogger(__name__)

@database_sync_to_async
def get_user_from_jwt(token):
    try:
        # Decode JWT token
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=['HS256'])
        logger.debug(f"JWT payload: {payload}")
        
        # Get user_id from payload (check both common field names)
        user_id = payload.get('user_id') or payload.get('id') or payload.get('sub')
        
        if user_id:
            user = CustomUser.objects.get(id=user_id)
            logger.debug(f"Successfully authenticated user: {user.email} (ID: {user.id})")
            return user
        else:
            logger.warning("No user_id found in JWT payload")
            
    except jwt.ExpiredSignatureError:
        logger.warning("JWT token has expired")
    except jwt.InvalidTokenError as e:
        logger.warning(f"Invalid JWT token: {e}")
    except CustomUser.DoesNotExist:
        logger.warning(f"User with ID {user_id} not found")
    except Exception as e:
        logger.error(f"Unexpected error in JWT authentication: {e}")
    
    return AnonymousUser()

class JWTAuthMiddleware(BaseMiddleware):
    async def __call__(self, scope, receive, send):
        # Initialize user as anonymous
        scope['user'] = AnonymousUser()
        
        # Get token from headers
        headers = dict(scope['headers'])
        token = None
        
        logger.debug(f"WebSocket headers: {headers}")
        
        # Look for JWT in headers (case-insensitive)
        if b'jwt' in headers:
            token = headers[b'jwt'].decode('utf-8')
            logger.debug("Found JWT token in 'jwt' header")
        elif b'authorization' in headers:
            auth_header = headers[b'authorization'].decode('utf-8')
            if auth_header.startswith('Bearer '):
                token = auth_header.split(' ')[1]
                logger.debug("Found JWT token in 'authorization' header")
        
        # Also check query parameters as fallback
        if not token:
            query_string = scope.get('query_string', b'').decode('utf-8')
            if 'token=' in query_string:
                for param in query_string.split('&'):
                    if param.startswith('token='):
                        token = param.split('=')[1]
                        logger.debug("Found JWT token in query parameters")
                        break
        
        # Authenticate user if token exists
        if token:
            logger.debug(f"Attempting to authenticate with token: {token[:20]}...")
            scope['user'] = await get_user_from_jwt(token)
        else:
            logger.warning("No JWT token found in headers or query parameters")
        
        return await super().__call__(scope, receive, send)