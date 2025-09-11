import os
import redis
import json
from datetime import datetime

# Use URL from env - Upstash uses rediss:// scheme
REDIS_URL = os.environ.get("REDIS_URL")
r = redis.from_url(REDIS_URL, decode_responses=True)
