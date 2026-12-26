FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /code

# Install dependencies first: Docker caches this layer until requirements change.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "psycopg[binary]>=3.1"

COPY app ./app
COPY alembic.ini ./
COPY alembic ./alembic

# Do not run the app as root.
RUN useradd --create-home appuser && chown -R appuser /code
USER appuser

EXPOSE 8000

# On every start: bring the database schema up to date, then start the API.
# Hosting platforms (like Render) provide the port in $PORT.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips '*'"]
