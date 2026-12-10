import os

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.routers import capturas, personas

load_dotenv()

# El esquema de la BD lo administra Alembic (alembic upgrade head).

app = FastAPI(
    title="Facial Dataset API",
    description="Backend para captura de rostros con OpenCV",
    version="2.0.0",
)

# Orígenes permitidos separados por comas (producción, staging, local)
CORS_ORIGINS = [
    origen.strip()
    for origen in os.getenv(
        "CORS_ORIGINS",
        "https://faceuni.up.railway.app,http://localhost:5173",
    ).split(",")
    if origen.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(PoolTimeoutError)
async def pool_agotado(request: Request, exc: PoolTimeoutError):
    """Si no hay conexiones libres, responder 503 rápido para que el cliente reintente."""
    print(f"❌ Pool BD agotado en {request.method} {request.url.path}: {exc}")
    return JSONResponse(
        status_code=503,
        content={"detail": "Servidor ocupado, intenta de nuevo en unos segundos."},
        headers={"Retry-After": "2"},
    )


app.include_router(personas.router)
app.include_router(capturas.router)


@app.get("/")
def root():
    return {"mensaje": "API de captura facial activa"}