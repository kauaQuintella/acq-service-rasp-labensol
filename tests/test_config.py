from src.config import RAIZ, Configuracao


def test_le_o_env(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("LOG_LEVEL=debug\nVISA_TIMEOUT_MS=1500\n")
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    monkeypatch.delenv("VISA_TIMEOUT_MS", raising=False)
    c = Configuracao(_env_file=env)
    assert c.log_level == "DEBUG"
    assert c.visa_timeout_ms == 1500


def test_db_path_relativo_parte_da_raiz():
    c = Configuracao(db_path="./data/x.db")
    assert c.db_path == RAIZ / "data" / "x.db"
