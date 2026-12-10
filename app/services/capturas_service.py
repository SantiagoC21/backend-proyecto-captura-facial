import os
import threading
import time

import cv2
import imutils
import numpy as np
from dotenv import load_dotenv

from app.services.drive_service import subir_foto_drive

load_dotenv()

FOTOS_DIR    = os.getenv("FOTOS_DIR", "./fotos")
CASCADE_PATH = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"

# Cada petición ya corre en su propio hilo: evitar que OpenCV abra más hilos internos
cv2.setNumThreads(int(os.getenv("OPENCV_THREADS", "1")))

# Un clasificador por hilo (CascadeClassifier no se comparte entre hilos de forma segura)
_local = threading.local()


def _clasificador() -> cv2.CascadeClassifier:
    clf = getattr(_local, "clf", None)
    if clf is None:
        clf = cv2.CascadeClassifier(CASCADE_PATH)
        _local.clf = clf
    return clf


def _detectar_rostro(frame):
    clf = _clasificador()
    gray  = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = clf.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6, minSize=(60, 60))
    if len(faces) > 0:
        return frame, faces

    for angulo in [90, 180, 270]:
        rotado = imutils.rotate_bound(frame, angulo)
        gray_r = cv2.cvtColor(rotado, cv2.COLOR_BGR2GRAY)
        faces  = clf.detectMultiScale(gray_r, scaleFactor=1.1, minNeighbors=6, minSize=(60, 60))
        if len(faces) > 0:
            print(f"  ✅ Rostro detectado con rotación {angulo}°")
            return rotado, faces

    return frame, []


def procesar_imagen(imagen_bytes: bytes) -> dict:
    """
    Decodifica, redimensiona y verifica que haya un rostro.
    No toca la BD ni el disco: devuelve los bytes JPEG listos para guardar.
    """
    t_total = time.time()

    t0    = time.time()
    nparr = np.frombuffer(imagen_bytes, np.uint8)
    frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    print(f"  ⏱ Decodificar:      {(time.time()-t0)*1000:.1f}ms")

    if frame is None:
        raise ValueError("No se pudo decodificar la imagen recibida.")

    t0    = time.time()
    frame = imutils.resize(frame, width=640)
    print(f"  ⏱ Resize:           {(time.time()-t0)*1000:.1f}ms")

    t0           = time.time()
    frame, faces = _detectar_rostro(frame)
    print(f"  ⏱ Detectar rostro:  {(time.time()-t0)*1000:.1f}ms — {len(faces)} rostros")

    if len(faces) == 0:
        print(f"  ⏱ Total servicio:   {(time.time()-t_total)*1000:.1f}ms — sin rostro")
        return {"rostros_detectados": 0, "jpeg_bytes": None}

    # Imagen completa sin recortar: ArcFace hará su propia detección y alineación
    _, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
    print(f"  ⏱ Total servicio:   {(time.time()-t_total)*1000:.1f}ms")

    return {"rostros_detectados": len(faces), "jpeg_bytes": buffer.tobytes()}


def guardar_local(aula: str, carpeta_persona: str, filename: str, jpeg_bytes: bytes) -> str:
    """Guarda el JPEG en ./fotos/{aula}/{carpeta_persona}/{filename} y devuelve la ruta."""
    path = os.path.join(FOTOS_DIR, aula, carpeta_persona)
    os.makedirs(path, exist_ok=True)
    full_path = os.path.join(path, filename)
    with open(full_path, "wb") as f:
        f.write(jpeg_bytes)
    return full_path


def subir_drive(jpeg_bytes: bytes, aula: str, carpeta_persona: str, filename: str) -> bool:
    """Sube a Drive. Devuelve True si salió bien; los fallos quedan para el job de exportación."""
    try:
        t0   = time.time()
        link = subir_foto_drive(jpeg_bytes, aula, carpeta_persona, filename)
        print(f"  ✅ Drive:           {(time.time()-t0)*1000:.1f}ms — {link}")
        return True
    except Exception as e:
        print(f"  ❌ Error Drive:     {e}")
        return False