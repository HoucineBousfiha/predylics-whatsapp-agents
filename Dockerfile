# Production image: FastAPI app + dependencies (+ the Whisper model baked in, so cold starts
# don't download 480 MB). Build:  docker build -t predylics-whatsapp-agents .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    HF_HOME=/opt/hf \
    PATH="/app/.venv/bin:$PATH" \
    PORT=8080

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
WORKDIR /app

# 1. dependencies only (cached layer while the lock file doesn't change)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# 2. speech model for voice notes (empty WHISPER_MODEL = skip, e.g. for fast CI builds)
ARG WHISPER_MODEL=small
RUN if [ -n "$WHISPER_MODEL" ]; then \
      python -c "from faster_whisper import WhisperModel; WhisperModel('$WHISPER_MODEL', device='cpu', compute_type='int8')"; \
    fi

# 3. application code and non-secret configuration
COPY app ./app
COPY config/catalog.yaml config/doctor.example.yaml ./config/
COPY data ./data

RUN useradd --system --uid 10001 app && mkdir -p /opt/hf && chown -R app /app /opt/hf
USER app
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health')"
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
