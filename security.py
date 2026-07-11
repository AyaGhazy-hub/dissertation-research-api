"""X-API-Key authentication for the middleware itself."""
import secrets

from fastapi import Header, HTTPException, status

from app.config import get_settings


async def require_api_key(x_api_key: str = Header(default="", alias="X-API-Key")) -> str:
    settings = get_settings()
    valid = settings.api_key_set

    if not valid:
        # Fail closed: never run an unauthenticated public endpoint.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server misconfigured: no API keys set.",
        )

    for candidate in valid:
        if secrets.compare_digest(x_api_key, candidate):
            return x_api_key

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid X-API-Key.",
    )
