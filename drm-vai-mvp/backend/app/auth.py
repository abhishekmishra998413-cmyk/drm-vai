import httpx
from fastapi import Header, HTTPException
from . import config


async def require_user(authorization: str | None = Header(default=None)) -> dict:
    if not config.SUPABASE_URL or not config.SUPABASE_ANON_KEY:
        raise HTTPException(status_code=503, detail="Backend Supabase configuration is missing.")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Sign in to use VAI.")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Sign in to use VAI.")

    async with httpx.AsyncClient(timeout=12) as client:
        try:
            response = await client.get(
                f"{config.SUPABASE_URL}/auth/v1/user",
                headers={
                    "apikey": config.SUPABASE_ANON_KEY,
                    "Authorization": f"Bearer {token}",
                },
            )
        except httpx.TimeoutException:
            raise HTTPException(status_code=504, detail="Authentication service timed out.")
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Could not verify your session.")

    if response.status_code != 200:
        raise HTTPException(
            status_code=401,
            detail="Your session is invalid or expired. Sign in again.",
        )

    try:
        user = response.json()
    except ValueError:
        raise HTTPException(status_code=502, detail="Authentication service returned an invalid response.")

    if not isinstance(user, dict) or not user.get("id"):
        raise HTTPException(status_code=502, detail="Authentication service returned an unexpected response.")
    return user
