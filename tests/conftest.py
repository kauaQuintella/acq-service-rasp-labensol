"""Fixtures compartilhadas pelos testes.

- banco_temp: engine SQLite em memória com PRAGMAs e tabelas criadas.
- sessao: sessão de banco de dados dentro de uma transação (rollback automático).
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from src.database import criar_engine
from src.models import Base


@pytest.fixture
def engine_temp(tmp_path):
    """Engine em arquivo temporário (WAL não funciona em :memory:)."""
    eng = criar_engine(f"sqlite:///{tmp_path / 'teste.db'}")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def sessao(engine_temp):
    with Session(engine_temp) as s:
        yield s
