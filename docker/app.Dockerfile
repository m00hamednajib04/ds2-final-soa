# Application image shared by backend (daphne), workflow worker, SkillGraphMCP server,
# dashboard and the one-shot contract deployer. Untrusted code never runs here: it is sent
# to the isolated evaluator over gRPC.
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.4 /uv /usr/local/bin/uv
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app:/app/backend
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project && rm /usr/local/bin/uv
COPY . .
RUN useradd --uid 10002 --create-home --shell /usr/sbin/nologin app \
    && mkdir -p /app/media /deployments && chown -R app:app /app/media /deployments
USER app
EXPOSE 8000
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "config.asgi:application"]
