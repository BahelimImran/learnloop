FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copies app/, alembic/, alembic.ini and seed/ (.dockerignore excludes venv and .env).
COPY . .

EXPOSE 8000

# Apply database migrations, then start the API. The seed is run separately:
#   docker compose exec learn-loop-backend python -m app.seed
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
