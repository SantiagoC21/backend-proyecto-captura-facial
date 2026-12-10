import os
import time
import uuid
from typing import Optional

from dotenv import load_dotenv
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.models.models import Foto, Persona
from app.schemas.schemas import CapturaResponse
from app.services.capturas_service import guardar_local, procesar_imagen, subir_drive
from app.services.drive_service import eliminar_carpeta_drive

load_dotenv()

MAX_FOTOS = int(os.getenv("MAX_FOTOS_POR_PERSONA", 10))

router = APIRouter(prefix="/capturas", tags=["Capturas"])


def _carpeta_persona(codigo: str, nombre: str) -> str:
    """Nombre de carpeta único: codigo + nombre, sin espacios."""
    return f"{codigo}_{nombre.replace(' ', '_')}"


def _contar_fotos(db: Session, persona_id: int) -> int:
    return db.execute(
        select(func.count()).select_from(Foto).where(Foto.persona_id == persona_id)
    ).scalar_one()


def _siguiente_indice(db: Session, persona_id: int) -> int:
    return db.execute(
        select(func.coalesce(func.max(Foto.indice), -1) + 1).where(Foto.persona_id == persona_id)
    ).scalar_one()


def _registrar_foto(persona_id: int, client_id: uuid.UUID, aula: str,
                    carpeta: str, jpeg_bytes: bytes) -> dict:
    """
    Transacción corta: bloquea la fila de la persona, asigna el índice,
    guarda el archivo e inserta la foto. El bloqueo solo afecta a peticiones
    de la misma persona.
    """
    with SessionLocal() as db, db.begin():
        bloqueada = db.execute(
            select(Persona.id).where(Persona.id == persona_id).with_for_update()
        ).scalar_one_or_none()
        if bloqueada is None:
            raise HTTPException(status_code=404, detail="Persona no encontrada.")

        # Reintento: el mismo client_id ya se registró
        existente = db.execute(
            select(Foto).where(Foto.client_id == client_id)
        ).scalar_one_or_none()
        total = _contar_fotos(db, persona_id)
        if existente is not None:
            return {"foto_id": existente.id, "ruta": existente.ruta_archivo or "",
                    "total": total, "nueva": False}

        if total >= MAX_FOTOS:
            raise HTTPException(status_code=400, detail="Límite de fotos alcanzado.")

        indice = _siguiente_indice(db, persona_id)
        ruta   = guardar_local(aula, carpeta, f"rostro_{indice:02d}.jpg", jpeg_bytes)

        foto = Foto(persona_id=persona_id, indice=indice, client_id=client_id, ruta_archivo=ruta)
        db.add(foto)
        db.flush()  # obtiene foto.id; el COMMIT ocurre al salir del bloque

        return {"foto_id": foto.id, "ruta": ruta, "total": total + 1, "nueva": True}


@router.post("/{persona_id}", response_model=CapturaResponse, status_code=201)
def capturar_foto(
    persona_id: int,
    imagen: UploadFile = File(...),
    client_id: Optional[uuid.UUID] = Form(None),
):
    t_total   = time.time()
    client_id = client_id or uuid.uuid4()  # el frontend v1 todavía no lo envía

    # 1. Verificación previa (transacción corta, la conexión se suelta al salir)
    t0 = time.time()
    with SessionLocal() as db:
        persona = db.get(Persona, persona_id)
        if persona is None:
            raise HTTPException(status_code=404, detail="Persona no encontrada.")
        aula    = persona.aula
        carpeta = _carpeta_persona(persona.codigo, persona.nombre)

        existente = db.execute(
            select(Foto).where(Foto.client_id == client_id)
        ).scalar_one_or_none()
        total_previo = _contar_fotos(db, persona_id)

        if existente is not None:
            return CapturaResponse(
                mensaje="Foto ya registrada (reintento).",
                foto_id=existente.id,
                ruta_archivo=existente.ruta_archivo or "",
                total_capturas=total_previo,
                limite_alcanzado=total_previo >= MAX_FOTOS,
            )
        if total_previo >= MAX_FOTOS:
            raise HTTPException(status_code=400, detail="Límite de fotos alcanzado.")
    print(f"⏱ BD verificación:    {(time.time()-t0)*1000:.1f}ms")

    # 2. Leer y procesar la imagen (sin conexión a BD)
    t0           = time.time()
    imagen_bytes = imagen.file.read()
    print(f"⏱ Leer imagen:        {(time.time()-t0)*1000:.1f}ms ({len(imagen_bytes)/1024:.1f}KB)")

    t0 = time.time()
    try:
        resultado = procesar_imagen(imagen_bytes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    print(f"⏱ Procesar imagen:    {(time.time()-t0)*1000:.1f}ms")

    if resultado["rostros_detectados"] == 0:
        return CapturaResponse(
            mensaje="No se detectó ningún rostro, intenta de nuevo.",
            foto_id=-1,
            ruta_archivo="",
            total_capturas=total_previo,
            limite_alcanzado=False,
        )

    # 3. Registrar (transacción corta con bloqueo de la persona)
    t0 = time.time()
    try:
        registro = _registrar_foto(persona_id, client_id, aula, carpeta, resultado["jpeg_bytes"])
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Conflicto al registrar la foto, reintenta.")
    print(f"⏱ BD registrar:       {(time.time()-t0)*1000:.1f}ms")

    # 4. Subir a Drive sin conexión a BD; si sale bien, marcarla como exportada
    if registro["nueva"]:
        t0 = time.time()
        filename = os.path.basename(registro["ruta"])
        if subir_drive(resultado["jpeg_bytes"], aula, carpeta, filename):
            with SessionLocal() as db, db.begin():
                db.execute(
                    update(Foto).where(Foto.id == registro["foto_id"]).values(exportado_drive=True)
                )
        print(f"⏱ Subir a Drive:      {(time.time()-t0)*1000:.1f}ms")

    print(f"⏱ TOTAL endpoint:     {(time.time()-t_total)*1000:.1f}ms")
    print("─────────────────────────────────")

    return CapturaResponse(
        mensaje="Rostro capturado correctamente." if registro["nueva"] else "Foto ya registrada (reintento).",
        foto_id=registro["foto_id"],
        ruta_archivo=registro["ruta"],
        total_capturas=registro["total"],
        limite_alcanzado=registro["total"] >= MAX_FOTOS,
    )


@router.delete("/reset/{persona_id}", status_code=200)
def resetear_fotos(
    persona_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Elimina todas las fotos de una persona para volver a capturar."""
    persona = db.get(Persona, persona_id)
    if not persona:
        raise HTTPException(status_code=404, detail="Persona no encontrada.")

    fotos = db.execute(select(Foto).where(Foto.persona_id == persona_id)).scalars().all()
    for foto in fotos:
        if foto.ruta_archivo and os.path.exists(foto.ruta_archivo):
            os.remove(foto.ruta_archivo)

    db.query(Foto).filter(Foto.persona_id == persona_id).delete()
    db.commit()

    background_tasks.add_task(
        eliminar_carpeta_drive,
        persona.aula,
        _carpeta_persona(persona.codigo, persona.nombre),
    )

    return {"mensaje": f"Fotos de {persona.nombre} eliminadas correctamente"}


@router.get("/foto/{foto_id}/imagen", tags=["Capturas"])
def servir_foto(foto_id: int, db: Session = Depends(get_db)):
    foto = db.get(Foto, foto_id)
    if not foto:
        raise HTTPException(status_code=404, detail="Foto no encontrada.")
    if not foto.ruta_archivo or not os.path.exists(foto.ruta_archivo):
        raise HTTPException(status_code=404, detail="Archivo de imagen no encontrado en disco.")
    return FileResponse(foto.ruta_archivo, media_type="image/jpeg")


@router.get("/{persona_id}", tags=["Capturas"])
def listar_fotos(persona_id: int, db: Session = Depends(get_db)):
    persona = db.get(Persona, persona_id)
    if not persona:
        raise HTTPException(status_code=404, detail="Persona no encontrada.")
    fotos = db.execute(
        select(Foto).where(Foto.persona_id == persona_id).order_by(Foto.indice)
    ).scalars().all()
    return {
        "persona": persona.nombre,
        "aula": persona.aula,
        "total": len(fotos),
        "fotos": [
            {"id": f.id, "indice": f.indice, "ruta": f.ruta_archivo, "fecha": f.capturado_en}
            for f in fotos
        ],
    }