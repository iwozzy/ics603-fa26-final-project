"""Movie overview embeddings for timeline storyline search."""

from alembic import op

revision = "0013_movie_embeddings"
down_revision = "0012_watchlist"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("ALTER TABLE movies ADD COLUMN embedding vector(1536)")


def downgrade() -> None:
    # The extension stays installed: other databases or tooling may use it.
    op.drop_column("movies", "embedding")
