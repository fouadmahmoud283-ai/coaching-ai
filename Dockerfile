FROM python:3.11-slim

WORKDIR /app

# Install runtime dependencies
COPY pyproject.toml /app/
RUN pip install --no-cache-dir poetry && \
    poetry config virtualenvs.create false && \
    poetry install --no-dev --no-interaction --no-ansi

COPY . /app

ENV PYTHONUNBUFFERED=1

# Render provides PORT env variable, default to 8000 if not set
ENV PORT=8000

CMD uvicorn app.main_factory:app --host 0.0.0.0 --port $PORT
