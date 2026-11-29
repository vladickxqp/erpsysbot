FROM python:3.13.18-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN useradd --create-home --uid 10001 vektor

FROM base AS runtime
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY alembic.ini pyproject.toml ./
COPY migrations ./migrations
COPY vektor ./vektor
RUN mkdir -p /data/uploads && chown -R vektor /data
USER vektor
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn vektor.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=*"]

FROM runtime AS dev
USER root
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY tests ./tests
USER vektor
