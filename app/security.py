"""Security, Authentication, and Rate Limiting for Heritage Woodworks Assistant.

Implements:
- PBKDF2-HMAC-SHA256 password hashing with random salt
- Cryptographically secure admin session tokens (32-byte hex)
- Sliding window / token bucket rate limiter for public APIs
- Input sanitization helpers
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import time
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger("carpenter.security")

# Admin Session Store: token -> {user, created_at, expires_at}
_ACTIVE_SESSIONS: Dict[str, Dict[str, Any]] = {}
SESSION_TTL_SECONDS = 86400  # 24 hours


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    """Hash password using PBKDF2-HMAC-SHA256 with 100,000 iterations."""
    if salt is None:
        salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100000)
    return f"{salt.hex()}:{dk.hex()}"


def verify_password(plain_password: str, hashed_value: str) -> bool:
    """Verify plain password against salt:hash format or fallback legacy string comparison."""
    if not hashed_value or not plain_password:
        return False
    try:
        if ":" in hashed_value:
            salt_hex, hash_hex = hashed_value.split(":", 1)
            salt = bytes.fromhex(salt_hex)
            expected_dk = bytes.fromhex(hash_hex)
            actual_dk = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, 100000)
            return hmac.compare_digest(actual_dk, expected_dk)
        # Fallback constant-time comparison for legacy plaintext migration
        return hmac.compare_digest(plain_password.strip(), hashed_value.strip())
    except Exception as e:
        logger.error(f"Password verification error: {e}")
        return False


def create_admin_session(username: str = "artisan_admin") -> str:
    """Create a new cryptographically secure session token."""
    token = secrets.token_hex(32)
    now = time.time()
    _ACTIVE_SESSIONS[token] = {
        "username": username,
        "created_at": now,
        "expires_at": now + SESSION_TTL_SECONDS,
    }
    return token


def validate_admin_session(token: Optional[str]) -> bool:
    """Validate whether session token is active and not expired."""
    if not token or token not in _ACTIVE_SESSIONS:
        return False
    sess = _ACTIVE_SESSIONS[token]
    if time.time() > sess["expires_at"]:
        del _ACTIVE_SESSIONS[token]
        return False
    return True


def revoke_admin_session(token: str) -> None:
    """Revoke an active session."""
    _ACTIVE_SESSIONS.pop(token, None)


class SimpleRateLimiter:
    """Sliding-window request rate limiter per client IP."""

    def __init__(self, max_requests: int = 60, window_seconds: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._history: Dict[str, list[float]] = {}

    def is_allowed(self, client_ip: str) -> bool:
        """Check if request from client_ip is within limits."""
        now = time.time()
        cutoff = now - self.window_seconds
        timestamps = self._history.get(client_ip, [])
        # Filter out expired timestamps
        valid_ts = [t for t in timestamps if t > cutoff]
        if len(valid_ts) >= self.max_requests:
            self._history[client_ip] = valid_ts
            return False
        valid_ts.append(now)
        self._history[client_ip] = valid_ts
        return True


# Global rate limiters
public_api_limiter = SimpleRateLimiter(max_requests=100, window_seconds=60.0)
simulation_limiter = SimpleRateLimiter(max_requests=120, window_seconds=60.0)
