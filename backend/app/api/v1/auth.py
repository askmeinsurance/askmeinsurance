import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.quickstart_service import quickstart_service
from app.services.user_limits_service import user_limits_service

logger = logging.getLogger("askmeinsurance.auth")

router = APIRouter(prefix="/auth", tags=["auth"])


class QuickstartRequest(BaseModel):
    mnemonic_id: str
    company: str | None = None
    is_new: bool = True


class QuickstartResponse(BaseModel):
    access_token: str
    refresh_token: str
    expires_at: int
    mnemonic_id: str


@router.get("/quickstart/generate")
async def generate_mnemonic() -> dict:
    try:
        mnemonic_id = quickstart_service.generate_unique_mnemonic()
        return {"mnemonic_id": mnemonic_id}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.post("/quickstart", response_model=QuickstartResponse)
async def quickstart(body: QuickstartRequest) -> QuickstartResponse:
    try:
        result = quickstart_service.sign_in(body.mnemonic_id, body.company, body.is_new)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        logger.exception("Quickstart sign_in failed: %s", exc)
        raise HTTPException(status_code=500, detail="Quickstart failed. Please try again.")

    # For returning users, check whether they still have messages remaining.
    if not body.is_new:
        try:
            await user_limits_service.check_message_limit(result["user_id"])
        except HTTPException as exc:
            if exc.status_code == 429:
                raise HTTPException(
                    status_code=429,
                    detail="You've reached your message limit. Please generate a new ID to continue.",
                )
            raise

    return QuickstartResponse(
        access_token=result["access_token"],
        refresh_token=result["refresh_token"],
        expires_at=result["expires_at"],
        mnemonic_id=result["mnemonic_id"],
    )
