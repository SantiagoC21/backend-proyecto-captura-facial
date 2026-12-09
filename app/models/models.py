from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import relationship

from app.database import Base


class Persona(Base):
    __tablename__ = "personas"

    id        = Column(Integer, primary_key=True)
    codigo    = Column(String(20), nullable=False, unique=True, index=True)
    nombre    = Column(String(100), nullable=False)
    aula      = Column(String(20), nullable=False, index=True)
    creado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    fotos = relationship(
        "Foto",
        back_populates="persona",
        cascade="all, delete",
        passive_deletes=True,  # el borrado lo hace la BD con ON DELETE CASCADE
    )


class Foto(Base):
    __tablename__ = "fotos"
    __table_args__ = (
        # Dos fotos de la misma persona no pueden tener el mismo número.
        # Su índice (persona_id, indice) también sirve para filtrar por persona_id.
        UniqueConstraint("persona_id", "indice", name="uq_fotos_persona_indice"),
        # Un reintento con el mismo client_id no crea otra fila
        UniqueConstraint("client_id", name="uq_fotos_client_id"),
        CheckConstraint("indice >= 0", name="ck_fotos_indice_no_negativo"),
    )

    id              = Column(Integer, primary_key=True)
    persona_id      = Column(Integer, ForeignKey("personas.id", ondelete="CASCADE"), nullable=False)
    indice          = Column(Integer, nullable=False)
    client_id       = Column(Uuid, nullable=True)
    object_key      = Column(String(512), nullable=True)
    ruta_archivo    = Column(String(255), nullable=True)  # heredado de v1 (ruta local)
    exportado_drive = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    capturado_en    = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    persona = relationship("Persona", back_populates="fotos")