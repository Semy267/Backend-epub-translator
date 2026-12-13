# AI EPUB Translator — Backend & Worker

Mesin backend asinkron untuk aplikasi **AI EPUB Translator**, dibangun menggunakan **FastAPI**, **Celery**, **Redis**, **PostgreSQL (SQLAlchemy + Alembic)**, dan **Socket.IO** untuk menerjemahkan buku `.epub` berukuran besar secara paralel, aman, dan dapat dilanjutkan (*resumable*).

---

## Fitur Utama

- **Proses Translasi Asinkron & Resumable:** Pemrosesan per *chapter* dan *chunk* melalui worker Celery dengan mekanisme *retry* serta pelacakan progres *real-time* via Socket.IO.
- **Multi-Provider LLM & BYOK Terenkripsi:** Mendukung NVIDIA NIM, Google Gemini, OpenAI, Anthropic, DeepSeek, Ollama, dan vLLM lengkap dengan *fallback* provider serta enkripsi API Key pengguna (BYOK).
- **Translation Memory (TM) & Semantic TM (`pgvector`):** Menyimpan hasil terjemahan sebelumnya untuk konsistensi istilah sekaligus menghemat pemakaian token LLM.
- **Glossary, Ekstraksi Karakter & Interoperabilitas:** Mendukung ekstraksi istilah/karakter otomatis serta impor/ekspor format **TBX** dan **TMX**.
- **Transactional Outbox & Notifikasi Telegram:** Pengiriman notifikasi status pekerjaan translasi secara terpisah (*decoupled*) melalui worker outbox.
- **Keamanan & Kontrol Akses:** Autentikasi JWT, *login guard*, *rate limiting* (SlowAPI + Redis), dan *security headers* middleware.

---

## Arsitektur Sistem

```text
┌──────────────────────────────────────────────┐
│             FastAPI Web Service              │
│   REST API + WebSocket (python-socketio)     │
└──────────┬───────────────────────┬───────────┘
           │                       │
           ▼                       ▼
     PostgreSQL                  Redis
   (Supabase / DB)     (Broker & Result Backend /
   (Data, TM, Jobs)       Rate Limiter Storage)
                                   │
                                   ▼
                            Celery Worker
                       (translation / extraction /
                          notification worker)
                                   │
                                   ▼
                         LLM Provider Factory
                    (NVIDIA NIM / Gemini / dll.)
                                   │
                                   ▼
                        EPUB Recompiler ➔ .epub
```

### Alur Kerja Singkat
1. **Upload & Parsing EPUB:** Client mengunggah file `.epub` ke API; `epub_service` mengekstrak metadata, daftar *chapter*, dan memecah konten menjadi *translation chunks*.
2. **Antrean Tugas (Celery + Redis):** Saat job translasi dijalankan, FastAPI mengirim task ke Redis agar diproses di background oleh `Celery Worker` tanpa memblokir request HTTP.
3. **Translasi & Translation Memory:** Worker memeriksa kecocokan di *Translation Memory*, menyisipkan *Glossary*, memanggil LLM Provider, memvalidasi kualitas/tag XHTML, lalu menyimpan progres per *chunk* ke PostgreSQL.
4. **Update Real-Time & Recompile:** Progres dikirim ke frontend lewat Socket.IO. Setelah selesai, `epub_recompiler` menyusun kembali file `.epub` hasil terjemahan untuk diunduh.

---

## Struktur Direktori

```text
backend/
├── alembic/                 # Skrip migrasi skema database (Alembic)
├── app/
│   ├── api/                 # Route handler REST API (auth, projects, jobs, glossary, tm, dll.)
│   ├── core/                # Konfigurasi env, database async/sync, Celery, Redis, Socket.IO, security
│   ├── extraction/          # Ekstraksi karakter & kandidat istilah glosarium
│   ├── interop/             # Impor/ekspor standar TBX dan TMX
│   ├── middleware/          # Middleware security headers
│   ├── models/              # Model ORM SQLAlchemy (projects, chapters, chunks, tm, outbox, dll.)
│   ├── notifications/       # Dispatcher & template notifikasi (Telegram)
│   ├── providers/           # Integrasi multi-provider LLM + factory & fallback
│   ├── repositories/        # Layer akses data terstruktur ke PostgreSQL
│   ├── schemas/             # Validasi payload & response Pydantic
│   ├── services/            # Logika bisnis (parsing/recompile EPUB, TM, cleanup, analytics)
│   ├── storage/             # Abstraksi penyimpanan file (.epub)
│   ├── workers/             # Task Celery (translasi, ekstraksi, notifikasi)
│   └── main.py              # Entrypoint aplikasi FastAPI + Socket.IO
├── tests/                   # Unit & security tests
├── Dockerfile               # Image container produksi (API + Celery)
├── docker-entrypoint.sh     # Menjalankan migrasi Alembic, Celery worker, & Uvicorn
└── requirements.txt         # Dependensi Python
```

---

## Ringkasan Modul API

| Modul (`app/api/`) | Prefix / Fungsi Utama |
| :--- | :--- |
| `auth.py` | Registrasi, login, dan manajemen sesi / mode tamu |
| `projects.py` | Upload `.epub`, daftar proyek, metadata, dan struktur *chapter* |
| `jobs.py` | Memulai, memantau status, menghentikan, dan mengunduh hasil translasi |
| `glossary.py` | Manajemen istilah glosarium serta impor/ekspor |
| `tm.py` | Pengelolaan *Translation Memory* & pencarian kemiripan teks |
| `extractions.py` | Ekstraksi karakter dan kandidat istilah otomatis oleh AI |
| `revisions.py` | Riwayat revisi dan penyuntingan hasil terjemahan per *chunk* |
| `analytics.py` | Statistik pemakaian token dan estimasi biaya translasi |
| `telegram.py` | Konfigurasi dan integrasi notifikasi bot Telegram |

---

## Pengembangan Lokal (*Local Development*)

### 1. Prasyarat
- Python 3.11+
- PostgreSQL & Redis (bisa dijalankan lewat `docker-compose.yml` di root proyek)

### 2. Setup Virtual Environment & Dependensi
```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1

pip install -r requirements.txt
pip install -e ./epub-ai-translator
```

### 3. Konfigurasi `.env` & Migrasi Database
Salin `.env.example` menjadi `.env`, isi `DATABASE_URL`, `REDIS_URL`, serta API key LLM, lalu jalankan migrasi:
```bash
alembic upgrade head
```

### 4. Menjalankan Service
```bash
# Terminal 1: Web API + Socket.IO
uvicorn app.main:app --reload --port 8000

# Terminal 2: Celery Worker
celery -A app.core.celery_app worker --loglevel=info --pool=solo
```

---

## Panduan Deployment (Railway + Supabase + Redis)

1. **Database PostgreSQL (Supabase):**
   - Gunakan connection string **Session Pooler** (port `5432`) untuk `DATABASE_URL` dan `DATABASE_SYNC_URL`.
2. **Redis Broker (Upstash / Railway Redis):**
   - Isi `REDIS_URL` (`rediss://...` untuk Upstash dengan TLS; aplikasi otomatis mengaktifkan konfigurasi SSL saat mendeteksi prefix `rediss://`).
3. **Service Backend di Railway:**
   - Hubungkan repo `Semy267/Backend-epub-translator` (otomatis memakai `Dockerfile` dan `docker-entrypoint.sh`).
   - Pastikan variabel environment utama terisi: `DATABASE_URL`, `REDIS_URL`, `LLM_PROVIDER` (mis. `qwen_nvidia` atau `gemini`), `NVIDIA_API_KEY`, `NVIDIA_MODEL` (mis. `google/gemma-3-12b-it` atau `nvidia/riva-translate-4b-instruct-v2`), dan `STORAGE_PATH=/app/storage`.
   - *(Opsional)* Tambahkan **Railway Volume** di `/app/storage` agar file `.epub` tidak hilang saat container di-redeploy.
