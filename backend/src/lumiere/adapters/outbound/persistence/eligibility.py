"""The timeline eligibility predicate, shared by every read scoped to a timeline.

It references ``movies.id`` and ``movies.release_date`` and binds ``:profile_id``.
"""

# A dated movie credited to a followed person or on the guest's watchlist.
# One EXISTS over a UNION ALL, not two OR'd EXISTS: an OR makes the planner
# hash both subqueries, scanning all of credits on every request, while this
# keeps each branch a per-movie index probe.
TIMELINE_ELIGIBLE = """
    movies.release_date IS NOT NULL AND EXISTS (
        SELECT 1
        FROM credits
        JOIN follows ON follows.person_id = credits.person_id
        WHERE credits.movie_id = movies.id AND follows.profile_id = :profile_id
        UNION ALL
        SELECT 1
        FROM watchlist
        WHERE watchlist.movie_id = movies.id AND watchlist.profile_id = :profile_id
    )
"""
