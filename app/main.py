from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.socketio_app import socket_app
from app.api.projects import router as projects_router
from app.api.jobs import router as jobs_router
from app.api.glossary import router as glossary_router
from app.api.analytics import router as analytics_router
from app.api.extractions import router as extractions_router
from app.api.revisions import router as revisions_router
from app.api.tm import router as tm_router
from app.api.auth import router as auth_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(
    title="AI EPUB Translator API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(projects_router)
app.include_router(jobs_router)
app.include_router(glossary_router)
app.include_router(analytics_router)
app.include_router(extractions_router)
app.include_router(revisions_router)
app.include_router(tm_router)
app.include_router(auth_router)



@app.get("/health")
async def health_check():
    return {"status": "ok", "app": "AI EPUB Translator API"}


app.mount("/socket.io", socket_app)
