"""Allow movies without a release date; downgrade fails rather than delete undated rows."""

from alembic import op

revision = "0011_nullable_movie_release_date"
down_revision = "0010_movies_credits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("movies", "release_date", nullable=True)


def downgrade() -> None:
    op.alter_column("movies", "release_date", nullable=False)
