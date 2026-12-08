"""Profile-owned watchlist of existing movies."""

from alembic import op

revision = "0012_watchlist"
down_revision = "0011_nullable_movie_release_date"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE watchlist (
            profile_id uuid NOT NULL REFERENCES guest_profiles(id),
            movie_id bigint NOT NULL REFERENCES movies(id),
            saved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            seen boolean NOT NULL DEFAULT false,
            PRIMARY KEY (profile_id, movie_id)
        )
    """)


def downgrade() -> None:
    op.drop_table("watchlist")
