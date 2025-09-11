web: gunicorn --bind 0.0.0.0 --workers 3 INE_Assignment.wsgi
websocket: daphne --bind 0.0.0.0 --port $PORT INE_Assignment.asgi:application
