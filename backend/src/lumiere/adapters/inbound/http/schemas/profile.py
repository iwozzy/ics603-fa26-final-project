from pydantic import BaseModel, ConfigDict

from lumiere.adapters.inbound.http.schemas.following import FollowingResponse
from lumiere.adapters.inbound.http.schemas.watchlist import WatchlistResponse


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, hide_input_in_errors=True)
    following: FollowingResponse
    watchlist: WatchlistResponse
