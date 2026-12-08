# Minimal image for the isolated evaluator: stdlib + grpcio + protobuf + pytest only.
# No application secrets, no Django, no web3. Runs as an unprivileged user.
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.4 /uv /usr/local/bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --only-group evaluator --no-install-project && rm /usr/local/bin/uv
COPY evaluator/ evaluator/
COPY tests/__init__.py tests/__init__.py
COPY tests/fixtures/ tests/fixtures/
COPY data/evaluation_fixtures/security_corpus.json data/evaluation_fixtures/security_corpus.json
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin evaluator \
    && find /app -type d -name __pycache__ -prune -exec rm -rf {} +
USER 10001:10001
EXPOSE 50051
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import socket; socket.create_connection(('127.0.0.1', 50051), 2)"
CMD ["python", "-m", "evaluator.grpc_server", "--address", "0.0.0.0:50051"]
