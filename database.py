"""MongoDB repositories and GridFS storage."""
import os
from datetime import datetime, timezone
from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.errors import ServerSelectionTimeoutError
from gridfs import GridFS

_client = None
_db = None
_fs = None


def get_db():
    global _client, _db, _fs
    if _db is None:
        uri = os.getenv("MONGODB_URI", "").strip()
        if not uri:
            raise RuntimeError("MongoDB is not configured. Set MONGODB_URI in .env.")
        _client = MongoClient(uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000, tz_aware=True)
        candidate = _client[os.getenv("MONGODB_DATABASE", "legal_contract_intelligence")]
        _ensure_indexes(candidate)
        _fs = GridFS(candidate)
        _db = candidate
    return _db


def fs():
    get_db()
    return _fs


def _ensure_indexes(db):
    db.users.create_index([("email", ASCENDING)], unique=True)
    db.sessions.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)
    for collection in ("contracts", "reports", "conversations", "messages", "review_jobs"):
        db[collection].create_index([("user_id", ASCENDING), ("updated_at", DESCENDING)])
    db.contracts.create_index([("user_id", ASCENDING), ("conversation_id", ASCENDING)])
    db.reports.create_index([("contract_id", ASCENDING), ("report_version", DESCENDING)])
    db.reports.create_index([("job_id", ASCENDING)], unique=True, sparse=True)
    db.messages.create_index([("contract_id", ASCENDING), ("conversation_id", ASCENDING), ("created_at", ASCENDING)])
    db.messages.create_index([("user_id", ASCENDING), ("contract_id", ASCENDING), ("request_id", ASCENDING)], unique=True, sparse=True)
    db.review_jobs.create_index([("status", ASCENDING), ("created_at", ASCENDING)])


def ping():
    return get_db().command("ping")


def now():
    return datetime.now(timezone.utc)
