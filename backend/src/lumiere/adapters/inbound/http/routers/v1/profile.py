from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response

from lumiere.adapters.inbound.http.context import COOKIE_NAME, quota_ip_key
from lumiere.adapters.inbound.http.deps import HttpServices
from lumiere.adapters.inbound.http.schemas.profile import ProfileResponse
from lumiere.domain.profile import ProfileSnapshot


def profile_router(services: HttpServices) -> APIRouter:
    router = APIRouter()

    @router.get(
        "/api/v1/profile",
        operation_id="getProfile",
        response_model=ProfileResponse,
        responses={500: {"description": "Profile failed"}},
    )
    async def get_profile(request: Request, response: Response) -> ProfileSnapshot:
        context = await services.guests.resolve(
            request.cookies.get(COOKIE_NAME),
            quota_ip_key(request, services),
            datetime.now(UTC),
        )
        result = await services.get_profile.execute(context)
        response.headers["Cache-Control"] = "no-store"
        return result

    return router
