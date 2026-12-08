"""Cookie sessions, Argon2 credentials, CSRF and auth dependencies."""
import hashlib, hmac, os, secrets, time
from datetime import timedelta
from fastapi import Request, HTTPException
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from database import get_db, now

hasher = PasswordHasher()
COOKIE = "lexreview_session"
CSRF_COOKIE = "lexreview_csrf"
WINDOW = 60
_attempts = {}


def normalize_email(value):
    return value.strip().casefold()


def token_hash(value):
    key = os.getenv("APP_SECRET_KEY", "lexreview-development-only").encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def rate_limit(key, maximum=8):
    moment = time.time()
    current = [v for v in _attempts.get(key, []) if moment-v < WINDOW]
    if len(current) >= maximum:
        raise HTTPException(429, "Too many attempts. Please wait a minute and try again.")
    current.append(moment); _attempts[key] = current


def create_session(user_id, response):
    db = get_db(); raw = secrets.token_urlsafe(48); csrf = secrets.token_urlsafe(32)
    hours = int(os.getenv("SESSION_EXPIRY_HOURS", "24"))
    expiry = now() + timedelta(hours=hours)
    db.sessions.insert_one({"user_id": user_id, "session_token_hash": token_hash(raw), "created_at": now(), "expires_at": expiry})
    secure = os.getenv("APP_ENV", "development") == "production"
    response.set_cookie(COOKIE, raw, httponly=True, secure=secure, samesite="lax", max_age=hours*3600, path="/")
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, secure=secure, samesite="lax", max_age=hours*3600, path="/")


def current_user(request: Request):
    raw = request.cookies.get(COOKIE)
    if not raw: raise HTTPException(401, "Please sign in.")
    db = get_db(); session = db.sessions.find_one({"session_token_hash": token_hash(raw), "expires_at": {"$gt": now()}})
    if not session: raise HTTPException(401, "Your session has expired. Please sign in again.")
    user = db.users.find_one({"_id": session["user_id"]})
    if not user: raise HTTPException(401, "Please sign in.")
    return user


def require_csrf(request: Request):
    cookie, header = request.cookies.get(CSRF_COOKIE), request.headers.get("x-csrf-token")
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise HTTPException(403, "Request verification failed. Refresh and try again.")


def logout(request, response):
    raw = request.cookies.get(COOKIE)
    if raw: get_db().sessions.delete_one({"session_token_hash": token_hash(raw)})
    response.delete_cookie(COOKIE, path="/"); response.delete_cookie(CSRF_COOKIE, path="/")
