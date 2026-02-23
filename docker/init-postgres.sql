-- PostgreSQL initialization script
-- Runs once when the postgres container is first created.

-- pgvector extension (for embedding similarity search)
CREATE EXTENSION IF NOT EXISTS vector;

-- Apache AGE extension (for graph storage)
CREATE EXTENSION IF NOT EXISTS age;
LOAD 'age';
SET search_path = ag_catalog, "$user", public;
