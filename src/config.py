"""Configuração do serviço via variáveis de ambiente / .env (pydantic-settings)."""
from __future__ import annotations

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parent.parent

class Configuracao(BaseSettings):
    """Todas as variáveis de configuração do serviço.

    Lidas do arquivo .env (ou do ambiente) na raiz do projeto.
    Variáveis opcionais têm valores-padrão documentados aqui.
    """

    model_config = SettingsConfigDict(
        env_file=RAIZ / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Banco de dados --------------------------------------------------
    db_path: Path = RAIZ / "data" / "labensol.db"
    """Caminho para o arquivo SQLite. Em produção, usar disco externo."""

    # --- Instrumento (VISA) ----------------------------------------------
    visa_backend: str = "@py"
    """Backend do PyVISA. Use '@py' para pyvisa-py (sem NI-VISA)."""

    instrument_serial: str = "C042765"
    """Número de série do osciloscópio. Usado para identificar o recurso VISA."""

    visa_timeout_ms: int = 2000
    """Timeout de comunicação VISA em ms. Manter na faixa 1 000–3 000 ms."""

    # --- Canal de comandos (ZeroMQ) --------------------------------------
    command_endpoint: str = "ipc:///tmp/labensol-acq.sock"
    """Endpoint ZeroMQ REQ/REP para comunicação FastAPI ↔ serviço."""

    # --- Gravação em lote ------------------------------------------------
    batch_interval_s: float = 1.0
    """Intervalo máximo entre gravações em lote (segundos)."""

    batch_max_rows: int = 50
    """Máximo de linhas por lote antes de gravar antecipadamente."""

    # --- Reconexão -------------------------------------------------------
    reconnect_backoff_min_s: float = 2.0
    """Espera mínima entre tentativas de reconexão (segundos)."""

    reconnect_backoff_max_s: float = 10.0
    """Espera máxima entre tentativas de reconexão (segundos)."""

    # --- Proteção contra falha repetida ----------------------------------
    resume_max_failures: int = 10
    """Número máximo de falhas de retomada seguidas antes de marcar 'erro'."""

    # --- Disco -----------------------------------------------------------
    disk_warn_pct: float = 80.0
    """Percentual de uso do disco que dispara o aviso DISCO_80."""

    # --- Logging ---------------------------------------------------------
    log_level: str = "INFO"
    """Nível de log: DEBUG, INFO, WARNING, ERROR, CRITICAL."""

    @field_validator("db_path", mode="after")
    @classmethod
    def _db_path_absoluto(cls, v: Path) -> Path:
        
        return v if v.is_absolute() else (RAIZ / v).resolve()   

    @field_validator("log_level", mode="before")
    @classmethod
    def _log_level_upper(cls, v: str) -> str:
        return v.upper()

    # --- Helpers ---------------------------------------------------------
    @property
    def database_url(self) -> str:
        """URL SQLAlchemy para o modo leitura/escrita."""
        return f"sqlite:///{self.db_path.resolve()}"

    @property
    def database_url_readonly(self) -> str:
        """URL SQLAlchemy em modo somente leitura (para o FastAPI)."""
        return f"sqlite:///file:{self.db_path.resolve()}?mode=ro&uri=true"


# Instância global — usada pelos outros módulos como `from src.config import cfg`
cfg = Configuracao()
