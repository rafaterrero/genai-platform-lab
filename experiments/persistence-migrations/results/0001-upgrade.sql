BEGIN;

CREATE TABLE genai.alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001_generations

CREATE TABLE genai.generations (
    generation_id UUID NOT NULL,
    product_id VARCHAR(64) NOT NULL,
    description TEXT NOT NULL,
    generation_fingerprint VARCHAR(64) NOT NULL,
    provider_name TEXT NOT NULL,
    model_profile TEXT NOT NULL,
    model_id TEXT NOT NULL,
    serving_id TEXT NOT NULL,
    deployment_version TEXT,
    configured_revision TEXT,
    reported_model TEXT,
    verified_revision TEXT,
    revision_evidence TEXT,
    prompt_version TEXT NOT NULL,
    prompt_fingerprint VARCHAR(64) NOT NULL,
    prompt_builder_version TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    temperature DOUBLE PRECISION NOT NULL,
    max_tokens BIGINT NOT NULL,
    seed BIGINT,
    finish_reason TEXT NOT NULL,
    input_tokens BIGINT,
    output_tokens BIGINT,
    inference_latency_ms DOUBLE PRECISION NOT NULL,
    generation_latency_ms DOUBLE PRECISION NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (generation_id),
    CONSTRAINT ck_generations_product_id CHECK (char_length(product_id) BETWEEN 1 AND 64),
    CONSTRAINT ck_generations_description CHECK (char_length(description) BETWEEN 1 AND 4000),
    CONSTRAINT ck_generations_fingerprint CHECK (generation_fingerprint ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_generations_prompt_fingerprint CHECK (prompt_fingerprint ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_generations_temperature CHECK (temperature BETWEEN 0 AND 2),
    CONSTRAINT ck_generations_max_tokens CHECK (max_tokens > 0),
    CONSTRAINT ck_generations_input_tokens CHECK (input_tokens IS NULL OR input_tokens >= 0),
    CONSTRAINT ck_generations_output_tokens CHECK (output_tokens IS NULL OR output_tokens >= 0),
    CONSTRAINT ck_generations_inference_latency CHECK (inference_latency_ms >= 0 AND inference_latency_ms < 'Infinity'::double precision),
    CONSTRAINT ck_generations_generation_latency CHECK (generation_latency_ms >= 0 AND generation_latency_ms < 'Infinity'::double precision),
    CONSTRAINT ck_generations_revision_evidence CHECK ((verified_revision IS NULL) = (revision_evidence IS NULL))
);

CREATE INDEX ix_generations_fingerprint ON genai.generations (generation_fingerprint);

REVOKE ALL ON TABLE genai.generations FROM PUBLIC;

GRANT SELECT, INSERT ON TABLE genai.generations TO genai_runtime;

INSERT INTO genai.alembic_version (version_num) VALUES ('0001_generations') RETURNING genai.alembic_version.version_num;

COMMIT;
