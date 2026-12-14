"""Engine SQLAlchemy e configuração de PRAGMAs para o SQLite.

Regra crítica: PRAGMAs DEVEM ser aplicados em cada nova conexão via evento
'connect'. Aplicar uma única vez não é suficiente em ambientes com múltiplas
conexões.

Dois modos:
  - escritor  : leitura e escrita, WAL, usado pelo serviço de aquisição.
  - somente leitura: usado pelo FastAPI; abre com mode=ro na URI.
"""

from __future__ import annotations

from sqlalchemy import Engine, create_engine, event


def _pragmas_escritor(dbapi_conn, _registro) -> None:
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA busy_timeout=5000")  # primeiro: protege os demais
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.execute("PRAGMA foreign_keys=ON")  # sem isto, CASCADE não funciona
    cur.close()


def _pragmas_leitor(dbapi_conn, _registro) -> None:
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA busy_timeout=5000")
    cur.execute("PRAGMA query_only=ON")  # recusa qualquer escrita
    cur.close()


def criar_engine(url: str, *, readonly: bool = False) -> Engine:
    """Engine do escritor (padrão) ou do leitor (readonly=True)."""
    if readonly and "mode=ro" not in url:
        raise ValueError(
            "engine readonly exige URL com mode=ro (cfg.database_url_readonly)"
        )
    engine = create_engine(url, connect_args={"check_same_thread": False})
    event.listen(engine, "connect", _pragmas_leitor if readonly else _pragmas_escritor)
    return engine
