"""Symmetric encryption for credentials stored at rest (Workday login
passwords, SMTP password) -- never plaintext in SQLite. Uses Fernet
(AES-128-CBC + HMAC), keyed from SECRET_KEY in .env. See .env.example for
how to generate that key.
"""
from cryptography.fernet import Fernet, InvalidToken

from .config import settings

_fernet: Fernet | None = None


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        if not settings.secret_key:
            raise RuntimeError(
                "SECRET_KEY is not set. Generate one (see backend/.env.example) "
                "before storing any credentials."
            )
        _fernet = Fernet(settings.secret_key.encode())
    return _fernet


def encrypt(plain: str) -> str:
    if not plain:
        return ""
    return _get_fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    if not token:
        return ""
    try:
        return _get_fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError(
            "Could not decrypt a stored credential -- SECRET_KEY may have "
            "changed since it was saved. Re-enter it in Settings."
        ) from exc
