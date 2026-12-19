# IELTS Speaking AI Telegram Bot

Working MVP for an AI-powered IELTS Speaking Telegram assessment bot.

## Current status

Phase 10 testing coverage is implemented. The repository includes project and Docker
configuration, aiogram startup, `/start`, `/help`, `/check`, `/test`, `/cancel`, inline menu
buttons, FFmpeg audio processing, OpenAI transcription, and Pydantic-validated IELTS/CEFR
evaluation output. Overall IELTS bands are calculated deterministically from criterion scores,
short samples receive provisional/low-confidence CEFR results, and quick-check/mock-test
sessions use temporary in-memory storage as a fallback. PostgreSQL SQLAlchemy models, async engine,
repositories, database session middleware, bot startup integration, and an initial Alembic migration
are included. Live PostgreSQL validation requires an available PostgreSQL/Docker runtime.

Run the automated suite locally:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The suite covers configuration, audio validation, transcription boundaries, evaluation schema
validation, scoring, CEFR confidence, quick-check history, mock-test structure, database metadata,
and bot router integration. Live Telegram, provider, FFmpeg conversion, PostgreSQL, Docker,
end-to-end human-examiner comparison, and production smoke testing still require their respective
runtime environments and credentials.

## Deployment

1. Copy `.env.example` to `.env` and set real `BOT_TOKEN`, `OPENAI_API_KEY`, and production
   `DATABASE_URL` values.
2. Start PostgreSQL and apply migrations:

   ```powershell
   docker compose up -d db
   docker compose run --rm migrate
   docker compose up -d bot
   ```

3. Confirm logs and restart policy:

   ```powershell
   docker compose logs -f bot
   docker compose ps
   ```

Docker Desktop and PostgreSQL runtime validation could not be completed in the current
environment. The Docker image includes FFmpeg and the Compose stack includes migrations,
PostgreSQL health checks, persistent data, and restart policy.

### Native Windows deployment (without Docker)

1. Install PostgreSQL 16+ and ensure `C:\Program Files\PostgreSQL\<version>\bin` is available.
2. Copy `.env.example` to `.env`, set real credentials, and set:

   ```env
   DATABASE_URL=postgresql+asyncpg://ielts:<password>@localhost:5432/ielts
   ```

3. Run `scripts\setup_native_postgres.ps1` in an elevated PowerShell prompt.
4. Install dependencies and run migrations:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   alembic upgrade head
   python -m app.main
   ```

For a combined migration/start helper, run `scripts\run_native.ps1`.

Pronunciation scoring is conservative: direct audio pronunciation analysis is not available
yet, and unsupported pronunciation claims are not returned as confirmed findings.

## Local prerequisites

- Python 3.11 or 3.12
- PostgreSQL 16 or Docker
- FFmpeg (bundled by `imageio-ffmpeg` for native runs; the Docker image includes it)

## Setup

1. Copy `.env.example` to `.env`.
2. Set `BOT_TOKEN` and `OPENAI_API_KEY`.
3. Create a virtual environment and install dependencies:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

4. Run the configuration smoke test:

   ```powershell
   pytest
   python -m app.main
   ```

With real `BOT_TOKEN` and `OPENAI_API_KEY` values in `.env`, `python -m app.main` starts
Telegram polling. Placeholder values intentionally prevent live startup.

Docker:

```powershell
docker compose up --build
```

The Docker image includes FFmpeg. Docker Desktop must be running.

