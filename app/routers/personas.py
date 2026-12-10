from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.models import Foto, Persona
from app.schemas.schemas import PersonaCreate, PersonaResponse, VerificarPersonaResponse

from app.services import storage_service as storage

router = APIRouter(prefix="/personas", tags=["Personas"])


def _contar_fotos(db: Session, persona_id: int) -> int:
    return db.execute(
        select(func.count()).select_from(Foto).where(Foto.persona_id == persona_id)
    ).scalar_one()


def _a_respuesta(p: Persona, total_fotos: int) -> PersonaResponse:
    return PersonaResponse(
        id=p.id,
        codigo=p.codigo,
        nombre=p.nombre,
        aula=p.aula,
        creado_en=p.creado_en,
        total_fotos=total_fotos,
    )


@router.post("/", response_model=PersonaResponse, status_code=201)
def crear_persona(datos: PersonaCreate, response: Response, db: Session = Depends(get_db)):
    """
    Idempotente: si el código ya existe con los mismos datos (p. ej. la primera
    petición se guardó pero la respuesta no llegó), devuelve esa persona con 200.
    """
    nombre_completo = f"{datos.apellidos} {datos.nombres}"
    persona = Persona(codigo=datos.codigo, nombre=nombre_completo, aula=datos.aula)
    db.add(persona)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existente = db.execute(
            select(Persona).where(Persona.codigo == datos.codigo)
        ).scalar_one()
        if existente.nombre != nombre_completo or existente.aula != datos.aula:
            raise HTTPException(
                status_code=409,
                detail="Ya existe una persona con ese código UNI registrada con otros datos.",
            )
        response.status_code = 200
        return _a_respuesta(existente, _contar_fotos(db, existente.id))

    db.refresh(persona)
    return _a_respuesta(persona, 0)


@router.get("/", response_model=List[PersonaResponse])
def listar_personas(aula: Optional[str] = None, db: Session = Depends(get_db)):
    """Una sola consulta con el total de fotos por persona (antes era N+1)."""
    conteo = (
        select(Foto.persona_id, func.count(Foto.id).label("total"))
        .group_by(Foto.persona_id)
        .subquery()
    )
    consulta = (
        select(Persona, func.coalesce(conteo.c.total, 0))
        .outerjoin(conteo, conteo.c.persona_id == Persona.id)
        .order_by(Persona.id)
    )
    if aula:
        consulta = consulta.where(Persona.aula == aula.strip().upper())

    return [_a_respuesta(p, total) for p, total in db.execute(consulta).all()]


@router.get("/{persona_id}", response_model=PersonaResponse)
def obtener_persona(persona_id: int, db: Session = Depends(get_db)):
    persona = db.get(Persona, persona_id)
    if not persona:
        raise HTTPException(status_code=404, detail="Persona no encontrada.")
    return _a_respuesta(persona, _contar_fotos(db, persona_id))


@router.delete("/{persona_id}", status_code=204)
def eliminar_persona(persona_id: int, db: Session = Depends(get_db)):
    persona = db.get(Persona, persona_id)
    if not persona:
        raise HTTPException(status_code=404, detail="Persona no encontrada.")

    claves = db.execute(
        select(Foto.object_key).where(Foto.persona_id == persona_id, Foto.object_key.is_not(None))
    ).scalars().all()

    db.delete(persona)  # las fotos se borran en la BD por ON DELETE CASCADE
    db.commit()

    storage.eliminar_objetos(claves)


@router.get("/verificar/{codigo}", response_model=VerificarPersonaResponse)
def verificar_persona(codigo: str, db: Session = Depends(get_db)):
    persona = db.execute(
        select(Persona).where(Persona.codigo == codigo.strip().upper())
    ).scalar_one_or_none()
    if persona:
        return VerificarPersonaResponse(
            existe=True,
            persona_id=persona.id,
            total_fotos=_contar_fotos(db, persona.id),
        )
    return VerificarPersonaResponse(existe=False, persona_id=None, total_fotos=0)