# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183

# Immutable base images
FROM ghcr.io/astral-sh/uv@sha256:b1e699368d24c57cda93c338a57a8c5a119009ba809305cc8e86986d4a006754 AS uv-image

FROM python@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b AS builder

COPY --from=uv-image /uv /uvx /usr/local/bin/

ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_NO_DEV=1

WORKDIR /app

# Install locked production dependencies first
COPY pyproject.toml uv.lock README.md LICENSE ./

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync \
    --locked \
    --no-dev \
    --no-install-project \
    --no-editable \
    --python /usr/local/bin/python3

# Install the application package
COPY src/ ./src/

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync \
    --locked \
    --no-dev \
    --no-editable \
    --python /usr/local/bin/python3

# Runtime stage
FROM python@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b AS runtime

LABEL org.opencontainers.image.title="GenAI Platform Engineering Lab"
LABEL org.opencontainers.image.description="Retail product description generation API"
LABEL org.opencontainers.image.licenses="Apache-2.0"

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONNOUSERSITE=1

WORKDIR /app

RUN groupadd --gid 10001 app \
    && useradd \
       --uid 10001 \
       --gid 10001 \
       --no-create-home \
       --shell /usr/sbin/nologin \
       app

COPY --from=builder /app/.venv /app/.venv

# Apply targeted operating system security updates
RUN apt-get update \
    && apt-get install -y \
       --only-upgrade \
       --no-install-recommends \
       libzstd1=1.5.7+dfsg-1+deb13u1 \
       login.defs=1:4.17.4-2+deb13u1 \
       passwd=1:4.17.4-2+deb13u1 \
    && rm -rf /var/lib/apt/lists/*

# Remove the unnecessary global package manager
RUN /usr/local/bin/python -m pip uninstall -y pip

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s \
    --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health/live', timeout=2).close()"

CMD ["uvicorn", "genai_platform.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
