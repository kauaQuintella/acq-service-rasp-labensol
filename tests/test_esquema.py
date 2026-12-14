import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError

from alembic import command
from src.config import cfg
from src.database import criar_engine
from src.models import Base


@pytest.fixture
def engine_alembic(tmp_path, monkeypatch):
    """Banco criado pelas MIGRAÇÕES (não por create_all)."""
    monkeypatch.setattr(cfg, "db_path", tmp_path / "alembic.db")
    command.upgrade(Config("alembic.ini"), "head")
    eng = criar_engine(cfg.database_url)
    yield eng
    eng.dispose()


EXP = text("""INSERT INTO experimentos
    (nome, responsavel, estado, inicio_utc_ms, config_json)
    VALUES ('t', 'Maria', :estado, 1000, '{}')""")


def test_upgrade_downgrade_upgrade(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "db_path", tmp_path / "x.db")
    c = Config("alembic.ini")
    command.upgrade(c, "head")
    command.downgrade(c, "base")
    command.upgrade(c, "head")


def test_migracao_igual_ao_modelo(engine_alembic):
    with engine_alembic.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"models.py e migração divergem: {diff}"


def test_uma_ativa_recusa_segunda(engine_alembic):
    with engine_alembic.begin() as c:
        c.execute(EXP, {"estado": "em_andamento"})
    with pytest.raises(IntegrityError), engine_alembic.begin() as c:
        c.execute(EXP, {"estado": "em_andamento"})


def test_uma_ativa_permite_varios_finalizados(engine_alembic):
    with engine_alembic.begin() as c:
        for _ in range(3):
            c.execute(EXP, {"estado": "finalizado"})
        c.execute(EXP, {"estado": "em_andamento"})


def test_check_estado_invalido(engine_alembic):
    with pytest.raises(IntegrityError), engine_alembic.begin() as c:
        c.execute(EXP, {"estado": "qualquer"})


def test_cascata_e_eventos_permanecem(engine_alembic):
    with engine_alembic.begin() as c:
        c.execute(EXP, {"estado": "finalizado"})
        c.execute(
            text("""INSERT INTO segmentos (experimento_id, numero,
            motivo_inicio, inicio_utc_ms, boot_id, relogio_sincronizado, deslocamento_s)
            VALUES (1, 1, 'inicio', 1000, 'b', 1, 0)""")
        )
        c.execute(
            text("""INSERT INTO series (experimento_id, fonte, tipo, rotulo)
            VALUES (1, 'CH1', 'PK2PK', 'Vpp_CH1')""")
        )
        c.execute(
            text("""INSERT INTO medidas (experimento_id, segmento_id, serie_id,
            ciclo, ts_utc_ms, t_exp_s, valor) VALUES (1, 1, 1, 1, 1000, 0.5, 3.1)""")
        )
        c.execute(
            text("""INSERT INTO eventos (experimento_id, ts_utc_ms, nivel, codigo)
            VALUES (1, 1000, 'info', 'INICIADO')""")
        )
    with engine_alembic.begin() as c:
        c.execute(text("DELETE FROM experimentos WHERE id = 1"))
    with engine_alembic.connect() as c:
        for tabela in ("medidas", "segmentos", "series"):
            assert c.execute(text(f"SELECT COUNT(*) FROM {tabela}")).scalar() == 0
        assert c.execute(text("SELECT COUNT(*) FROM eventos")).scalar() == 1
        assert c.execute(text("SELECT experimento_id FROM eventos")).scalar() is None


def test_serie_duplicada_recusada(engine_alembic):
    ins = text("""INSERT INTO series (experimento_id, fonte, tipo, rotulo)
                  VALUES (1, 'CH1', 'PK2PK', :r)""")
    with engine_alembic.begin() as c:
        c.execute(EXP, {"estado": "finalizado"})
        c.execute(ins, {"r": "a"})
    with pytest.raises(IntegrityError), engine_alembic.begin() as c:
        c.execute(ins, {"r": "b"})  # mesma (exp, fonte, tipo)


def test_ids_nao_reaproveitados(engine_alembic):
    with engine_alembic.begin() as c:
        c.execute(EXP, {"estado": "finalizado"})
        c.execute(EXP, {"estado": "finalizado"})
        c.execute(text("DELETE FROM experimentos WHERE id = 2"))
        c.execute(EXP, {"estado": "finalizado"})
        assert c.execute(text("SELECT MAX(id) FROM experimentos")).scalar() == 3


def test_leitor_recusa_escrita(engine_alembic):
    leitor = criar_engine(cfg.database_url_readonly, readonly=True)
    try:
        with leitor.connect() as c, pytest.raises(OperationalError, match="readonly"):
            c.execute(EXP, {"estado": "finalizado"})
    finally:
        leitor.dispose()
