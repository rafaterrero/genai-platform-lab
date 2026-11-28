BEGIN;

-- Running downgrade 0001_generations ->

DROP INDEX genai.ix_generations_fingerprint;

DROP TABLE genai.generations;

DELETE FROM genai.alembic_version WHERE genai.alembic_version.version_num = '0001_generations';

COMMIT;
