"""Testes da configuração do banco de dados.

Verifica que os PRAGMAs corretos são aplicados a cada nova conexão.
Critério de aceite da Fase 0: este arquivo deve passar com 'pytest'.
"""
from __future__ import annotations

import pytest
from sqlalchemy import text

from src.database import criar_engine
from src.models import Base


@pytest.fixture
def engine_temp(tmp_path):
    """Engine SQLite em arquivo temporário (WAL não funciona em :memory:)."""
    eng = criar_engine(f"sqlite:///{tmp_path / 'teste.db'}")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


def _pragma(connection, nome: str) -> str:
    """Lê o valor de um PRAGMA via conexão SQLAlchemy."""
    result = connection.execute(text(f"PRAGMA {nome}"))
    return result.scalar()


class TestPragmas:
    """Verifica que os PRAGMAs são aplicados em cada conexão."""

    def test_journal_mode_wal(self, engine_temp):
        """PRAGMA journal_mode deve ser 'wal'."""
        with engine_temp.connect() as conn:
            assert _pragma(conn, "journal_mode") == "wal"

    def test_foreign_keys_on(self, engine_temp):
        """PRAGMA foreign_keys deve ser 1 (ativo)."""
        with engine_temp.connect() as conn:
            assert _pragma(conn, "foreign_keys") == 1

    def test_synchronous_normal(self, engine_temp):
        """PRAGMA synchronous deve ser 1 (NORMAL)."""
        with engine_temp.connect() as conn:
            # 0=OFF, 1=NORMAL, 2=FULL, 3=EXTRA
            assert _pragma(conn, "synchronous") == 1

    def test_busy_timeout(self, engine_temp):
        """PRAGMA busy_timeout deve ser 5000 ms."""
        with engine_temp.connect() as conn:
            assert _pragma(conn, "busy_timeout") == 5000

    def test_pragmas_em_nova_conexao(self, engine_temp):
        """Pragma deve ser aplicado em cada nova conexão, não só na primeira."""
        # Força duas conexões independentes e verifica as duas.
        for _ in range(2):
            with engine_temp.connect() as conn:
                assert _pragma(conn, "journal_mode") == "wal"
                assert _pragma(conn, "foreign_keys") == 1


class TestEsquema:
    """Verifica que o esquema foi criado corretamente."""

    def test_tabelas_existem(self, engine_temp):
        """Todas as 5 tabelas do esquema devem existir."""
        tabelas_esperadas = {
            "experimentos",
            "segmentos",
            "series",
            "medidas",
            "eventos",
        }
        with engine_temp.connect() as conn:
            resultado = conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            )
            tabelas_criadas = {row[0] for row in resultado}

        assert tabelas_esperadas.issubset(tabelas_criadas), (
            f"Tabelas faltando: {tabelas_esperadas - tabelas_criadas}"
        )

    def test_indice_uma_ativa_existe(self, engine_temp):
        """O índice parcial 'uma_ativa' deve existir na tabela experimentos."""
        with engine_temp.connect() as conn:
            resultado = conn.execute(
                text(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='index' AND name='uma_ativa'"
                )
            )
            assert resultado.fetchone() is not None, (
                "Índice 'uma_ativa' não encontrado"
            )

    def test_indice_uma_ativa_e_parcial(self, engine_temp):
        with engine_temp.connect() as conn:
            ddl = conn.execute(text(
                "SELECT sql FROM sqlite_master WHERE name='uma_ativa'")).scalar()
        assert "em_andamento" in ddl
        assert "UNIQUE" in ddl.upper()