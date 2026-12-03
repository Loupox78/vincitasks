# syntax=docker/dockerfile:1

# ---- Étape build : installation des dépendances dans /install ----
FROM python:3.15-slim AS build

WORKDIR /src
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


# ---- Image finale ----
FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VINCITASKS_DB=/tmp/vincitasks.db

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin vincitasks

COPY --from=build /install /usr/local

WORKDIR /app
COPY wsgi.py .
COPY app/ app/

ARG APP_VERSION=0.0.0-dev
ENV APP_VERSION=${APP_VERSION}

USER 10001
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=2)"]

CMD ["gunicorn", "-b", "0.0.0.0:8000", "wsgi:app"]
