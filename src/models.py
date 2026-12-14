"""Modelos SQLAlchemy do serviço de aquisição (esquema versão 1).

Fonte de verdade do desenho: SCHEMA.md. Este módulo só descreve as tabelas;
PRAGMAs de conexão (WAL, foreign_keys, ...) ficam na criação do engine.

Requer Python 3.10+ e SQLAlchemy 2.0+.
"""

from __future__ import annotations

from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    REAL,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    MetaData,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    WriteOnlyMapped,
    mapped_column,
    relationship,
)

# Nomes determinísticos para constraints: o Alembic (principalmente no modo
# batch do SQLite) precisa deles para alterar/remover constraints depois.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    # str -> TEXT e float -> REAL, como no esquema original.
    type_annotation_map: ClassVar[dict] = {
        str: Text,
        float: REAL,
    }


# ---------------------------------------------------------------------------
# experimentos
# ---------------------------------------------------------------------------
class Experimento(Base):
    """Um registro por experimento, do clique em Iniciar até Parar."""

    __tablename__ = "experimentos"
    __table_args__ = (
        CheckConstraint(
            "estado IN ('em_andamento','finalizado','erro')",
            name="estado_valido",
        ),
        # Só um experimento ativo por vez (há um único instrumento).
        Index(
            "uma_ativa",
            "estado",
            unique=True,
            sqlite_where=text("estado = 'em_andamento'"),
        ),
        {"sqlite_autoincrement": True},  # ids nunca reaproveitados
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str]
    responsavel: Mapped[str]
    observacao: Mapped[str | None]
    estado: Mapped[str]  # em_andamento | finalizado | erro
    motivo_erro: Mapped[str | None]
    inicio_utc_ms: Mapped[int]
    fim_utc_ms: Mapped[int | None]
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    instrumento_idn: Mapped[str | None]
    versao_servico: Mapped[str | None]

    # O banco faz o CASCADE (passive_deletes=True): o SQLAlchemy não precisa
    # carregar milhões de linhas para apagá-las.
    segmentos: Mapped[list[Segmento]] = relationship(
        back_populates="experimento",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Segmento.numero",
    )
    series: Mapped[list[Serie]] = relationship(
        back_populates="experimento",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    # Coleções potencialmente enormes: write-only impede carregar tudo sem querer.
    medidas: WriteOnlyMapped[Medida] = relationship(
        back_populates="experimento",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    # ON DELETE SET NULL: eventos sobrevivem como histórico.
    eventos: Mapped[list[Evento]] = relationship(
        back_populates="experimento",
        passive_deletes=True,
    )


# DESC não cabe como string em __table_args__; definido após a classe.
Index("idx_exp_inicio", Experimento.inicio_utc_ms.desc())


# ---------------------------------------------------------------------------
# segmentos
# ---------------------------------------------------------------------------
class Segmento(Base):
    """Trecho contínuo de medição com configuração conhecida do osciloscópio."""

    __tablename__ = "segmentos"
    __table_args__ = (
        UniqueConstraint("experimento_id", "numero"),
        CheckConstraint(
            "motivo_inicio IN ('inicio','retomada','reconexao')",
            name="motivo_inicio_valido",
        ),
        CheckConstraint(
            "motivo_fim IN "
            "('parada','instrumento_perdido','servico_encerrado','queda')",
            name="motivo_fim_valido",
        ),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    experimento_id: Mapped[int] = mapped_column(
        ForeignKey("experimentos.id", ondelete="CASCADE")
    )
    numero: Mapped[int]  # 1, 2, 3...
    motivo_inicio: Mapped[str]  # inicio | retomada | reconexao
    motivo_fim: Mapped[str | None]  # NULL enquanto aberto
    inicio_utc_ms: Mapped[int]
    fim_utc_ms: Mapped[int | None]  # NULL enquanto aberto
    boot_id: Mapped[str]
    relogio_sincronizado: Mapped[bool] = mapped_column(Boolean)  # 0/1
    deslocamento_s: Mapped[float]
    lacuna_antes_s: Mapped[float | None]  # NULL = desconhecida (1º segmento: 0)
    # Retrato do osciloscópio; none_as_null => None vira NULL do SQL (e não 'null').
    config_osc_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON(none_as_null=True)
    )
    config_osc_mudou: Mapped[bool | None] = mapped_column(Boolean)  # NULL = 1º segmento

    experimento: Mapped[Experimento] = relationship(back_populates="segmentos")
    medidas: WriteOnlyMapped[Medida] = relationship(
        back_populates="segmento",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


# ---------------------------------------------------------------------------
# series
# ---------------------------------------------------------------------------
class Serie(Base):
    """Uma grandeza medida em um experimento (fonte + tipo)."""

    __tablename__ = "series"
    __table_args__ = (
        UniqueConstraint("experimento_id", "fonte", "tipo"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    experimento_id: Mapped[int] = mapped_column(
        ForeignKey("experimentos.id", ondelete="CASCADE")
    )
    fonte: Mapped[str]  # CH1..CH4 (whitelist fica no serviço, sem CHECK)
    tipo: Mapped[str]  # PK2PK, MEAN...
    rotulo: Mapped[str]  # Vpp_CH1 (unicidade garantida pelo serviço)
    unidade: Mapped[str | None]

    experimento: Mapped[Experimento] = relationship(back_populates="series")
    medidas: WriteOnlyMapped[Medida] = relationship(
        back_populates="serie",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


# ---------------------------------------------------------------------------
# medidas
# ---------------------------------------------------------------------------
class Medida(Base):
    """Cada valor lido do osciloscópio. É a tabela que mais cresce."""

    __tablename__ = "medidas"
    __table_args__ = (
        Index("idx_medidas_exp", "experimento_id", "id"),  # ao vivo
        Index("idx_medidas_serie", "serie_id", "id"),  # resumo e comparação
        {"sqlite_autoincrement": True},  # id é o cursor do "ao vivo"
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Desnormalizado de propósito: evita JOIN na consulta do ao vivo.
    experimento_id: Mapped[int] = mapped_column(
        ForeignKey("experimentos.id", ondelete="CASCADE")
    )
    segmento_id: Mapped[int] = mapped_column(
        ForeignKey("segmentos.id", ondelete="CASCADE")
    )
    serie_id: Mapped[int] = mapped_column(ForeignKey("series.id", ondelete="CASCADE"))
    ciclo: Mapped[int]  # continua entre segmentos
    ts_utc_ms: Mapped[int]
    t_exp_s: Mapped[float]  # deslocamento do segmento + tempo no segmento
    valor: Mapped[float]

    experimento: Mapped[Experimento] = relationship(back_populates="medidas")
    segmento: Mapped[Segmento] = relationship(back_populates="medidas")
    serie: Mapped[Serie] = relationship(back_populates="medidas")


# ---------------------------------------------------------------------------
# eventos
# ---------------------------------------------------------------------------
class Evento(Base):
    """Registro de acontecimentos relevantes (avisos, erros, marcos)."""

    __tablename__ = "eventos"
    __table_args__ = (
        CheckConstraint(
            "nivel IN ('info','aviso','erro')",
            name="nivel_valido",
        ),
        Index("idx_eventos_exp", "experimento_id", "id"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # NULL para eventos do serviço em geral; SET NULL ao apagar o experimento.
    experimento_id: Mapped[int | None] = mapped_column(
        ForeignKey("experimentos.id", ondelete="SET NULL")
    )
    ts_utc_ms: Mapped[int]
    nivel: Mapped[str]  # info | aviso | erro
    codigo: Mapped[str]  # AGUARDANDO_TRIGGER, RETOMADO, PARADO...
    mensagem: Mapped[str | None]

    experimento: Mapped[Experimento | None] = relationship(back_populates="eventos")
