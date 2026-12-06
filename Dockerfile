FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8765 \
    MCL10N_ONLINE=1 \
    MAX_UPLOAD_MB=512 \
    UPLOAD_TTL_MIN=60 \
    LIBRARY_DIR=/app/library

WORKDIR /app

# Create unprivileged runtime user; /app/library stays root-owned (OS-level read-only to appuser)
RUN adduser --disabled-password --gecos "" appuser

COPY toolkit /app/toolkit
COPY library /app/library

RUN chown -R root:root /app/library /app/toolkit && chmod -R a+rX /app/library /app/toolkit

USER appuser
WORKDIR /app/toolkit

EXPOSE 8765

CMD ["python", "-m", "mcl10n", "serve", "--no-browser"]
