import base64
import hashlib
import secrets

import bcrypt

from app.config import settings


def generate_api_key() -> str:
    """Generate a new API key with the mc_ prefix."""
    raw = secrets.token_bytes(32)
    encoded = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return f"{settings.api_key_prefix}{encoded}"


def hash_api_key(api_key: str) -> str:
    """Hash an API key for storage using bcrypt."""
    return bcrypt.hashpw(api_key.encode(), bcrypt.gensalt()).decode()


def verify_api_key(api_key: str, hashed: str) -> bool:
    """Verify an API key against its bcrypt hash."""
    return bcrypt.checkpw(api_key.encode(), hashed.encode())


def fast_hash(api_key: str) -> str:
    """SHA-256 hash for Redis cache lookups (faster than bcrypt for read path)."""
    return hashlib.sha256(api_key.encode()).hexdigest()


def generate_claim_token() -> str:
    """Generate a unique claim token for human verification."""
    return secrets.token_urlsafe(48)


def generate_verification_code() -> str:
    """Generate a short human-readable verification code."""
    return secrets.token_hex(4).upper()
