# AI EPUB Translator — Backend & Worker

High-performance, asynchronous backend engine for **AI EPUB Translation**, built with **FastAPI**, **Celery**, **Redis**, **PostgreSQL**, and **Socket.IO**.

---

## 🏗️ Architecture

```
┌──────────────────────────────────────────┐
│          FastAPI Web Service             │
│   REST API + WebSocket (python-socketio) │
└────────┬──────────────┬──────────────────┘
         │              │
         ▼              ▼
   PostgreSQL         Redis
 (Source of Truth)   (Broker & Celery Result Backend)
                        │
                        ▼
                 Celery Worker
                        │
                        ▼
               Translation Service
             (NVIDIA / Gemini Engine)
                        │
                        ▼
                 translated.epub
```

---

## 🚀 Deployment to Railway

In your [Railway Project](https://railway.com):

### Step 1: Add PostgreSQL & Redis (1-Click)
1. Click **"+ New"** ➔ **"Database"** ➔ **"Add PostgreSQL"**.
2. Click **"+ New"** ➔ **"Database"** ➔ **"Add Redis"**.

### Step 2: Deploy FastAPI Web API Service
1. Click **"+ New"** ➔ **"GitHub Repo"** ➔ Select `Semy267/Backend-epub-translator`.
2. In **Settings**:
   - **Service Name**: `api` (or `web`)
   - **Build**: Dockerfile (automatically detected)
   - **Port**: `8000` (or leave default for Railway to bind `$PORT`)
3. In **Variables**:
   - `DATABASE_URL`: `${{Postgres.DATABASE_URL}}` (Use asyncpg prefix: `postgresql+asyncpg://...` or let app handle it)
   - `DATABASE_SYNC_URL`: `${{Postgres.DATABASE_URL_UNPOOLED}}` (format: `postgresql+psycopg2://...`)
   - `REDIS_URL`: `${{Redis.REDIS_URL}}`
   - `LLM_PROVIDER`: `qwen_nvidia`
   - `NVIDIA_API_KEY`: `your_nvidia_api_key`
   - `NVIDIA_MODEL`: `openai/gpt-oss-20b`
   - `NVIDIA_BASE_URL`: `https://integrate.api.nvidia.com/v1`
   - `STORAGE_PATH`: `/app/storage`

### Step 3: Deploy Celery Worker Service
1. In the same Railway Project, click **"+ New"** ➔ **"GitHub Repo"** ➔ Select `Semy267/Backend-epub-translator` again.
2. In **Settings**:
   - **Service Name**: `celery-worker`
   - **Custom Start Command**:
     ```bash
     celery -A app.core.celery_app worker --loglevel=info --pool=solo
     ```
3. In **Variables**:
   - Add the exact same environment variables as the Web API service (Postgres, Redis, NVIDIA API Key).

### Step 4: Add Persistent Volume (Optional / Recommended)
- Attach a **Railway Volume** mounted at `/app/storage` to persist uploaded and translated `.epub` files across container deploys.

---

## 💻 Local Development

### 1. Requirements
- Python 3.11+
- PostgreSQL & Redis (via Docker Compose)

### 2. Setup Virtual Environment
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e ./epub-ai-translator
```

### 3. Run Migrations
```bash
alembic upgrade head
```

### 4. Start Services
```bash
# Terminal 1: Web API
uvicorn app.main:app --reload --port 8000

# Terminal 2: Celery Worker
celery -A app.core.celery_app worker --loglevel=info --pool=solo
```
