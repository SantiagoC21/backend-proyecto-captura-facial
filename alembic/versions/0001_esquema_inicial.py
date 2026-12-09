"""esquema inicial

Representa las tablas tal como las creaba Base.metadata.create_all()
antes de usar Alembic (versión v1-linea-base).

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "personas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("codigo", sa.String(length=20), nullable=False),
        sa.Column("nombre", sa.String(length=100), nullable=False),
        sa.Column("aula", sa.String(length=20), nullable=False),
        sa.Column("creado_en", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_personas_id", "personas", ["id"])
    op.create_index("ix_personas_codigo", "personas", ["codigo"], unique=True)
    op.create_index("ix_personas_aula", "personas", ["aula"])

    op.create_table(
        "fotos",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("persona_id", sa.Integer(), nullable=False),
        sa.Column("ruta_archivo", sa.String(length=255), nullable=False),
        sa.Column("capturado_en", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["persona_id"], ["personas.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_fotos_id", "fotos", ["id"])


def downgrade() -> None:
    op.drop_index("ix_fotos_id", table_name="fotos")
    op.drop_table("fotos")
    op.drop_index("ix_personas_aula", table_name="personas")
    op.drop_index("ix_personas_codigo", table_name="personas")
    op.drop_index("ix_personas_id", table_name="personas")
    op.drop_table("personas")