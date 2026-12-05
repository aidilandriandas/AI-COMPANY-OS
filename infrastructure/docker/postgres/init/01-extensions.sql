-- Dijalankan sekali saat volume database pertama kali dibuat.
-- Migrasi Alembic (0001_enable_pgvector) juga memastikan ekstensi ini aktif.
CREATE EXTENSION IF NOT EXISTS vector;
