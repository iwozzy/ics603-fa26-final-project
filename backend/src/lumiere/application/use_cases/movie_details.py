from lumiere.application.ports.movie_details import MovieDetailsUnitOfWorkFactory
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import MovieDetailsFailed
from lumiere.domain.movie_details import MovieDetails
from lumiere.domain.timeline import valid_movie_id


class GetMovieDetails:
    def __init__(self, factory: MovieDetailsUnitOfWorkFactory) -> None:
        self.factory = factory

    async def execute(
        self, movie_id: int, include_credits: bool, context: GuestContext
    ) -> MovieDetails:
        if not valid_movie_id(movie_id):
            raise MovieDetailsFailed("invalid_request")
        async with self.factory() as uow:
            details = await uow.movie_details.read(
                context.profile_id, movie_id, with_credits=include_credits
            )
        # Unknown and not-on-this-timeline are indistinguishable by design.
        if details is None:
            raise MovieDetailsFailed("not_found")
        return details
