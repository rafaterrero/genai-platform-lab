BEGIN;

CREATE ROLE genai_migrator
    LOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOREPLICATION
    NOBYPASSRLS
    CONNECTION LIMIT 3
    PASSWORD :'migration_password';

CREATE ROLE genai_runtime
    LOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOREPLICATION
    NOBYPASSRLS
    CONNECTION LIMIT 40
    PASSWORD :'runtime_password';

REVOKE ALL ON DATABASE genai_platform FROM PUBLIC;

GRANT CONNECT ON DATABASE genai_platform
    TO genai_migrator, genai_runtime;

REVOKE ALL ON SCHEMA public FROM PUBLIC;

CREATE SCHEMA genai AUTHORIZATION genai_migrator;

REVOKE ALL ON SCHEMA genai FROM PUBLIC;

GRANT USAGE ON SCHEMA genai TO genai_runtime;

ALTER ROLE genai_migrator IN DATABASE genai_platform
    SET search_path TO genai;

ALTER ROLE genai_runtime IN DATABASE genai_platform
    SET search_path TO genai;

COMMIT;
