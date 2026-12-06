FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_DATA_DIR=/data

WORKDIR /app
COPY requirements.txt ./
RUN apt-get update \
    && apt-get install --no-install-recommends -y ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 autobook \
    && useradd --uid 10001 --gid autobook --no-create-home --shell /usr/sbin/nologin autobook \
    && mkdir -p /data \
    && chown autobook:autobook /data \
    && chmod 0700 /data

COPY --chown=10001:10001 . /app
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.parse, urllib.request; host=urllib.parse.urlsplit(os.environ.get('APP_URL','http://localhost:8000')).netloc; req=urllib.request.Request('http://127.0.0.1:8000/api/healthz',headers={'Host':host}); urllib.request.urlopen(req,timeout=3).close()"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]

