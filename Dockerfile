FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ACTIVITY_TRACKER_DB_PATH=/data/activity_tracker.db \
    WEB_HOST=0.0.0.0 \
    WEB_PORT=8000

WORKDIR /app

# Install uv for fast, reproducible dependency installation
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN uv pip install --system --no-cache . && \
    mkdir -p /data

VOLUME ["/data"]

EXPOSE 8000

CMD ["activity-tracker", "serve", "--host", "0.0.0.0", "--port", "8000"]
