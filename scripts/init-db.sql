-- Enable pgvector on the default database. Alembic owns schema; this only
-- ensures the extension is present before migrations run.
CREATE EXTENSION IF NOT EXISTS vector;
