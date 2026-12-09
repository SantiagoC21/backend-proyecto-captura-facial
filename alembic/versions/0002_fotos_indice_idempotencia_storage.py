"""fotos: indice, idempotencia y storage; fechas con zona horaria; limpieza de índices

- fotos.indice: número de foto por persona, con UNIQUE (persona_id, indice)
- fotos.client_id: clave de idempotencia (UUID) enviada por el navegador
- fotos.object_key: clave del objeto en el bucket
- fotos.exportado_drive: control del job de exportación a Drive
- fotos.ruta_archivo pasa a nullable (dato heredado de v1)
- creado_en / capturado_en: timestamptz, NOT NULL, default now()
- Elimina índices redundantes ix_fotos_id e ix_personas_id
- FK fotos.persona_id con ON DELETE CASCADE

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Zona horaria en la que el backend v1 guardó las fechas (datetime.now() del contenedor)
TZ_ORIGEN = "UTC"
FK_FOTOS_PERSONA = "fotos_persona_id_fkey"


def upgrade() -> None:
    # ---------- 1. Columnas nuevas en fotos ----------
    op.add_column("fotos", sa.Column("indice", sa.Integer(), nullable=True))
    op.add_column("fotos", sa.Column("client_id", sa.Uuid(), nullable=True))
    op.add_column("fotos", sa.Column("object_key", sa.String(length=512), nullable=True))
    op.add_column(
        "fotos",
        sa.Column("exportado_drive", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )

    # Numerar las fotos existentes de cada persona por orden de captura (0, 1, 2, ...)
    op.execute(
        """
        UPDATE fotos AS f
        SET indice = n.rn - 1
        FROM (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY persona_id ORDER BY capturado_en NULLS LAST, id
                   ) AS rn
            FROM fotos
        ) AS n
        WHERE f.id = n.id
        """
    )

    # Las fotos del sistema v1 ya se subieron a Drive: no reexportarlas
    op.execute("UPDATE fotos SET exportado_drive = true")

    op.alter_column("fotos", "indice", existing_type=sa.Integer(), nullable=False)
    op.alter_column("fotos", "ruta_archivo", existing_type=sa.String(length=255), nullable=True)
    op.create_unique_constraint("uq_fotos_persona_indice", "fotos", ["persona_id", "indice"])
    op.create_unique_constraint("uq_fotos_client_id", "fotos", ["client_id"])
    op.create_check_constraint("ck_fotos_indice_no_negativo", "fotos", "indice >= 0")

    # ---------- 2. Fechas con zona horaria, NOT NULL y default now() ----------
    for tabla, columna in (("personas", "creado_en"), ("fotos", "capturado_en")):
        op.alter_column(
            tabla,
            columna,
            existing_type=sa.DateTime(),
            type_=sa.DateTime(timezone=True),
            postgresql_using=f"{columna} AT TIME ZONE '{TZ_ORIGEN}'",
        )
        op.execute(f"UPDATE {tabla} SET {columna} = now() WHERE {columna} IS NULL")
        op.alter_column(
            tabla,
            columna,
            existing_type=sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        )

    # ---------- 3. Índices redundantes (la PK ya indexa id) ----------
    op.drop_index("ix_fotos_id", table_name="fotos")
    op.drop_index("ix_personas_id", table_name="personas")

    # ---------- 4. FK con ON DELETE CASCADE ----------
    op.drop_constraint(FK_FOTOS_PERSONA, "fotos", type_="foreignkey")
    op.create_foreign_key(
        FK_FOTOS_PERSONA, "fotos", "personas", ["persona_id"], ["id"], ondelete="CASCADE"
    )


def downgrade() -> None:
    # ---------- 4. FK sin cascada ----------
    op.drop_constraint(FK_FOTOS_PERSONA, "fotos", type_="foreignkey")
    op.create_foreign_key(FK_FOTOS_PERSONA, "fotos", "personas", ["persona_id"], ["id"])

    # ---------- 3. Índices redundantes ----------
    op.create_index("ix_personas_id", "personas", ["id"])
    op.create_index("ix_fotos_id", "fotos", ["id"])

    # ---------- 2. Fechas sin zona horaria, nullable y sin default ----------
    for tabla, columna in (("personas", "creado_en"), ("fotos", "capturado_en")):
        op.alter_column(
            tabla,
            columna,
            existing_type=sa.DateTime(timezone=True),
            type_=sa.DateTime(),
            nullable=True,
            server_default=None,
            postgresql_using=f"{columna} AT TIME ZONE '{TZ_ORIGEN}'",
        )

    # ---------- 1. Columnas nuevas en fotos ----------
    op.drop_constraint("ck_fotos_indice_no_negativo", "fotos", type_="check")
    op.drop_constraint("uq_fotos_client_id", "fotos", type_="unique")
    op.drop_constraint("uq_fotos_persona_indice", "fotos", type_="unique")

    op.execute("UPDATE fotos SET ruta_archivo = COALESCE(ruta_archivo, object_key, '')")
    op.alter_column("fotos", "ruta_archivo", existing_type=sa.String(length=255), nullable=False)

    op.drop_column("fotos", "exportado_drive")
    op.drop_column("fotos", "object_key")
    op.drop_column("fotos", "client_id")
    op.drop_column("fotos", "indice")