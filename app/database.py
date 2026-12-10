import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

# Conexiones por worker = DB_POOL_SIZE + DB_MAX_OVERFLOW.
# Regla: workers x (pool_size + max_overflow) < max_connections de Postgres, con margen.
DB_POOL_SIZE    = int(os.getenv("DB_POOL_SIZE", "5"))
DB_MAX_OVERFLOW = int(os.getenv("DB_MAX_OVERFLOW", "5"))
# Si no hay conexión libre en este tiempo, falla rápido (503) en vez de esperar 30 s
DB_POOL_TIMEOUT = int(os.getenv("DB_POOL_TIMEOUT", "5"))

engine = create_engine(
    DATABASE_URL,
    pool_size=DB_POOL_SIZE,
    max_overflow=DB_MAX_OVERFLOW,
    pool_timeout=DB_POOL_TIMEOUT,
    pool_pre_ping=True,   # descarta conexiones cerradas por Postgres antes de usarlas
    pool_recycle=1800,    # renueva conexiones con más de 30 min
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """Sesión por petición para endpoints rápidos (lecturas y escrituras simples)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()