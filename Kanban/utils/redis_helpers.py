from .redis_client import r
import json
from datetime import datetime, timezone

# Presence: sets are good for list of online users per board
def add_presence(board_id, user_id):
    key = f"board:{board_id}:online"
    r.sadd(key, user_id)
    # optional expiry to auto-clean (not remove members, but keep key TTL)
    r.expire(key, 60*60*24)  # keep for 24h

def remove_presence(board_id, user_id):
    r.srem(f"board:{board_id}:online", user_id)

def get_online_users(board_id):
    return list(r.smembers(f"board:{board_id}:online") or [])

# Typing indicators: per-card keys with small TTL using SET with expiry
def set_typing(card_id, user_id, ttl=3):
    key = f"card:{card_id}:typing:{user_id}"
    r.set(key, datetime.now(timezone.utc).isoformat(), ex=ttl)

def get_typing_users(card_id):
    prefix = f"card:{card_id}:typing:"
    # Redis doesn't have direct prefix scan without touching DB; use keys (ok for small scale)
    keys = r.keys(f"{prefix}*")
    users = [k.split(":")[-1] for k in keys]
    return users

# Card lock (lightweight)
def try_acquire_lock(card_id, user_id, ttl=5):
    key = f"card:{card_id}:lock"
    # setnx equivalent: set with nx=True
    return r.set(key, user_id, nx=True, ex=ttl)

def release_lock(card_id, user_id):
    key = f"card:{card_id}:lock"
    val = r.get(key)
    if val == str(user_id):
        r.delete(key)
        return True
    return False

# Notifications (list per user)
def push_notification(user_id, payload, ttl=60*60*24):
    key = f"user:{user_id}:notifications"
    r.lpush(key, json.dumps(payload))
    r.expire(key, ttl)

def get_notifications(user_id, count=50):
    key = f"user:{user_id}:notifications"
    items = r.lrange(key, 0, count-1)
    return [json.loads(i) for i in items]

