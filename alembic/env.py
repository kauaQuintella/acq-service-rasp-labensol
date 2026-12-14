"""Configuração do ambiente Alembic.

Importa os modelos SQLAlchemy para que o autogenerate detecte as tabelas.
Lê a URL do banco de src.config para manter uma única fonte de verdade.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Garante que 'src' seja encontrado quando alembic é invocado da raiz do projeto.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# Importar Base para que o autogenerate veja todas as tabelas.
from src.models import Base  # noqa: E402
from src.config import cfg   # noqa: E402

# Configuração do logging do alembic.ini
config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Metadados do esquema alvo — usado pelo autogenerate.
target_metadata = Base.metadata


def _get_url() -> str:
    """URL do banco, lida de src.config (que lê do .env)."""
    return cfg.database_url


def run_migrations_offline() -> None:
    """Modo 'offline': gera SQL sem conectar ao banco.

    Útil para gerar scripts de migração para revisar antes de aplicar.
    """
    url = _get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,  # necessário para ALTER TABLE no SQLite
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Modo 'online': conecta ao banco e aplica as migrações diretamente."""
    # Substitui a URL do alembic.ini pela do config do projeto.
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _get_url()

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,  # uma conexão por migração; sem pool persistente
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,  # necessário para ALTER TABLE no SQLite
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
