"""
Almacenamiento de fotos en el Railway Bucket (compatible con S3).

Estructura de claves:  {aula}/{codigo}_{nombre}/{client_id}.jpg
El nombre legible (rostro_00.jpg ...) se genera al exportar a Drive, usando fotos.indice.
"""
import os
import threading
import uuid
from typing import Iterable, Optional

import boto3
from botocore.config import Config
from dotenv import load_dotenv

load_dotenv()


def _env(*nombres: str, default: Optional[str] = None) -> Optional[str]:
    """Primer valor definido entre varios nombres de variable posibles."""
    for nombre in nombres:
        valor = os.getenv(nombre)
        if valor:
            return valor
    return default


S3_ENDPOINT   = _env("S3_ENDPOINT", "AWS_ENDPOINT_URL", "ENDPOINT")
S3_REGION     = _env("S3_REGION", "AWS_DEFAULT_REGION", "AWS_REGION", "REGION")
S3_ACCESS_KEY = _env("S3_ACCESS_KEY_ID", "AWS_ACCESS_KEY_ID", "ACCESS_KEY_ID")
S3_SECRET_KEY = _env("S3_SECRET_ACCESS_KEY", "AWS_SECRET_ACCESS_KEY", "SECRET_ACCESS_KEY")
S3_BUCKET     = _env("S3_BUCKET", "AWS_S3_BUCKET_NAME", "BUCKET_NAME", "BUCKET")

URL_EXPIRA_S      = int(os.getenv("S3_URL_EXPIRA_S", "300"))
S3_MAX_CONEXIONES = int(os.getenv("S3_MAX_CONEXIONES", "50"))  # >= hilos del worker

_cliente = None
_cliente_lock = threading.Lock()


def _s3():
    """Cliente S3 único para toda la app (boto3 client es seguro entre hilos)."""
    global _cliente
    if _cliente is None:
        with _cliente_lock:
            if _cliente is None:
                faltan = [
                    nombre for nombre, valor in {
                        "endpoint": S3_ENDPOINT,
                        "region": S3_REGION,
                        "access key": S3_ACCESS_KEY,
                        "secret key": S3_SECRET_KEY,
                        "bucket": S3_BUCKET,
                    }.items() if not valor
                ]
                if faltan:
                    raise RuntimeError(f"Faltan variables del bucket: {', '.join(faltan)}")

                _cliente = boto3.client(
                    "s3",
                    endpoint_url=S3_ENDPOINT,
                    region_name=S3_REGION,
                    aws_access_key_id=S3_ACCESS_KEY,
                    aws_secret_access_key=S3_SECRET_KEY,
                    config=Config(
                        signature_version="s3v4",
                        s3={"addressing_style": "virtual"},
                        retries={"max_attempts": 3, "mode": "standard"},
                        max_pool_connections=S3_MAX_CONEXIONES,
                        connect_timeout=5,
                        read_timeout=15,
                    ),
                )
    return _cliente


# ---------- Nombres ----------

def carpeta_persona(codigo: str, nombre: str) -> str:
    """codigo + nombre sin espacios (mismo formato que las carpetas de Drive)."""
    return f"{codigo}_{nombre.replace(' ', '_')}"


def prefijo_persona(aula: str, codigo: str, nombre: str) -> str:
    return f"{aula}/{carpeta_persona(codigo, nombre)}/"


def clave_foto(aula: str, codigo: str, nombre: str, client_id: uuid.UUID) -> str:
    return f"{prefijo_persona(aula, codigo, nombre)}{client_id}.jpg"


# ---------- Operaciones ----------

def subir_foto(clave: str, jpeg_bytes: bytes) -> None:
    _s3().put_object(
        Bucket=S3_BUCKET,
        Key=clave,
        Body=jpeg_bytes,
        ContentType="image/jpeg",
    )


def eliminar_objetos(claves: Iterable[str]) -> None:
    """Borra objetos por clave. Best effort: registra el error y continúa."""
    for clave in claves:
        try:
            _s3().delete_object(Bucket=S3_BUCKET, Key=clave)
        except Exception as e:
            print(f"❌ Error borrando del bucket {clave}: {e}")


def url_temporal(clave: str) -> str:
    """URL prefirmada para ver una foto del bucket privado."""
    return _s3().generate_presigned_url(
        "get_object",
        Params={"Bucket": S3_BUCKET, "Key": clave},
        ExpiresIn=URL_EXPIRA_S,
    )