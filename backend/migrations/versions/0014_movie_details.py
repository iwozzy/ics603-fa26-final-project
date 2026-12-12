"""Movie detail columns filled by movie credits hydration."""

import sqlalchemy as sa
from alembic import op

revision = "0014_movie_details"
down_revision = "0013_movie_embeddings"
branch_labels = None
depends_on = None

_TEXT_COLUMNS = ("tmdb_backdrop_path", "homepage", "imdb_id", "tagline")


def upgrade() -> None:
    op.add_column("movies", sa.Column("tmdb_backdrop_path", sa.Text(), nullable=True))
    op.add_column("movies", sa.Column("homepage", sa.Text(), nullable=True))
    op.add_column("movies", sa.Column("imdb_id", sa.Text(), nullable=True))
    op.add_column("movies", sa.Column("runtime", sa.Integer(), nullable=True))
    op.add_column("movies", sa.Column("tagline", sa.Text(), nullable=True))


def downgrade() -> None:
    for column in (*_TEXT_COLUMNS, "runtime"):
        op.drop_column("movies", column)
