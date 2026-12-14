
```bash
(venv) pi@labensol:~/github/acq-service-rasp-labensol $ ./scripts/testar.sh
>> Raiz:   /home/pi/github/acq-service-rasp-labensol
>> Python: Python 3.11.2 | SQLite: 3.40.1

============================= test session starts ==============================
platform linux -- Python 3.11.2, pytest-9.2.0, pluggy-1.7.0 -- /home/pi/github/acq-service-rasp-labensol/venv/bin/python
cachedir: .pytest_cache
rootdir: /home/pi/github/acq-service-rasp-labensol
configfile: pyproject.toml
collected 19 items                                                             

tests/test_config.py::test_le_o_env PASSED                               [  5%]
tests/test_config.py::test_db_path_sempre_absoluto FAILED                [ 10%]
tests/test_database.py::TestPragmas::test_journal_mode_wal PASSED        [ 15%]
tests/test_database.py::TestPragmas::test_foreign_keys_on PASSED         [ 21%]
tests/test_database.py::TestPragmas::test_synchronous_normal PASSED      [ 26%]
tests/test_database.py::TestPragmas::test_busy_timeout PASSED            [ 31%]
tests/test_database.py::TestPragmas::test_pragmas_em_nova_conexao PASSED [ 36%]
tests/test_database.py::TestEsquema::test_tabelas_existem PASSED         [ 42%]
tests/test_database.py::TestEsquema::test_indice_uma_ativa_existe PASSED [ 47%]
tests/test_database.py::TestEsquema::test_indice_uma_ativa_e_parcial PASSED [ 52%]
tests/test_esquema.py::test_upgrade_downgrade_upgrade PASSED             [ 57%]
tests/test_esquema.py::test_migracao_igual_ao_modelo PASSED              [ 63%]
tests/test_esquema.py::test_uma_ativa_recusa_segunda PASSED              [ 68%]
tests/test_esquema.py::test_uma_ativa_permite_varios_finalizados PASSED  [ 73%]
tests/test_esquema.py::test_check_estado_invalido PASSED                 [ 78%]
tests/test_esquema.py::test_cascata_e_eventos_permanecem PASSED          [ 84%]
tests/test_esquema.py::test_serie_duplicada_recusada PASSED              [ 89%]
tests/test_esquema.py::test_ids_nao_reaproveitados PASSED                [ 94%]
tests/test_esquema.py::test_leitor_recusa_escrita FAILED                 [100%]

=================================== FAILURES ===================================
_________________________ test_db_path_sempre_absoluto _________________________

    def test_db_path_sempre_absoluto():
>       assert Configuracao(db_path="./data/x.db").db_path.is_absolute()
E       AssertionError: assert False
E        +  where False = is_absolute()
E        +    where is_absolute = PosixPath('data/x.db').is_absolute
E        +      where PosixPath('data/x.db') = Configuracao(db_path=PosixPath('data/x.db'), visa_backend='@py', instrument_serial='C042765', visa_timeout_ms=2000, command_endpoint='ipc:///tmp/labensol-acq.sock', batch_interval_s=1.0, batch_max_rows=50, reconnect_backoff_min_s=2.0, reconnect_backoff_max_s=10.0, resume_max_failures=10, disk_warn_pct=80.0, log_level='INFO').db_path
E        +        where Configuracao(db_path=PosixPath('data/x.db'), visa_backend='@py', instrument_serial='C042765', visa_timeout_ms=2000, command_endpoint='ipc:///tmp/labensol-acq.sock', batch_interval_s=1.0, batch_max_rows=50, reconnect_backoff_min_s=2.0, reconnect_backoff_max_s=10.0, resume_max_failures=10, disk_warn_pct=80.0, log_level='INFO') = Configuracao(db_path='./data/x.db')

tests/test_config.py:15: AssertionError
__________________________ test_leitor_recusa_escrita __________________________

self = <sqlalchemy.engine.base.Connection object at 0x7fa4328a10>
engine = Engine(sqlite:///file%3A/tmp/pytest-of-pi/pytest-1/test_leitor_recusa_escrita0/alembic.db?mode=ro&uri=true)
connection = None, _has_events = None, _allow_revalidate = True
_allow_autobegin = True

    def __init__(
        self,
        engine: Engine,
        connection: Optional[PoolProxiedConnection] = None,
        _has_events: Optional[bool] = None,
        _allow_revalidate: bool = True,
        _allow_autobegin: bool = True,
    ):
        """Construct a new Connection."""
        self.engine = engine
        self.dialect = dialect = engine.dialect
    
        if connection is None:
            try:
>               self._dbapi_connection = engine.raw_connection()
                                         ^^^^^^^^^^^^^^^^^^^^^^^

venv/lib/python3.11/site-packages/sqlalchemy/engine/base.py:149: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
venv/lib/python3.11/site-packages/sqlalchemy/engine/base.py:3299: in raw_connection
    return self.pool.connect()
           ^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:445: in connect
    return _ConnectionFairy._checkout(self)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:1324: in _checkout
    fairy = _ConnectionRecord.checkout(pool)
            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:709: in checkout
    rec = pool._do_get()
          ^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/impl.py:176: in _do_get
    with util.safe_reraise():
venv/lib/python3.11/site-packages/sqlalchemy/util/langhelpers.py:166: in __exit__
    raise exc_value.with_traceback(exc_tb)
venv/lib/python3.11/site-packages/sqlalchemy/pool/impl.py:174: in _do_get
    return self._create_connection()
           ^^^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:386: in _create_connection
    return _ConnectionRecord(self)
           ^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:671: in __init__
    self.__connect()
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:939: in __connect
    with util.safe_reraise():
venv/lib/python3.11/site-packages/sqlalchemy/util/langhelpers.py:166: in __exit__
    raise exc_value.with_traceback(exc_tb)
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:931: in __connect
    )._exec_w_sync_on_first_run(self.dbapi_connection, self)
      ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/event/attr.py:500: in _exec_w_sync_on_first_run
    self(*args, **kw)
venv/lib/python3.11/site-packages/sqlalchemy/event/attr.py:514: in __call__
    fn(*args, **kw)
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

dbapi_conn = <sqlite3.Connection object at 0x7fa45d23e0>
_connection_record = <sqlalchemy.pool.base._ConnectionRecord object at 0x7fa464c750>

    def _aplicar_pragmas(dbapi_conn, _connection_record) -> None:
        """Callback invocado a cada nova conexão DBAPI.
    
        Configura os PRAGMAs necessários:
        - WAL: leitores não bloqueiam o escritor e escrita sobrevive a quedas.
        - synchronous=NORMAL: boa proteção com melhor desempenho que FULL.
        - foreign_keys=ON: necessário para ON DELETE CASCADE/SET NULL funcionar.
        - busy_timeout=5000: espera até 5 s antes de lançar 'database is locked'.
        """
        cur = dbapi_conn.cursor()
>       cur.execute("PRAGMA journal_mode=WAL")
E       sqlite3.OperationalError: attempt to write a readonly database

src/database.py:26: OperationalError

The above exception was the direct cause of the following exception:

engine_alembic = Engine(sqlite:////tmp/pytest-of-pi/pytest-1/test_leitor_recusa_escrita0/alembic.db)

    def test_leitor_recusa_escrita(engine_alembic):
        leitor = criar_engine(cfg.database_url_readonly, readonly=True)
        try:
>           with leitor.connect() as c:
                 ^^^^^^^^^^^^^^^^

tests/test_esquema.py:108: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 
venv/lib/python3.11/site-packages/sqlalchemy/engine/base.py:3275: in connect
    return self._connection_cls(self)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/engine/base.py:151: in __init__
    Connection._handle_dbapi_exception_noconnection(
venv/lib/python3.11/site-packages/sqlalchemy/engine/base.py:2432: in _handle_dbapi_exception_noconnection
    raise sqlalchemy_exception.with_traceback(exc_info[2]) from e
venv/lib/python3.11/site-packages/sqlalchemy/engine/base.py:149: in __init__
    self._dbapi_connection = engine.raw_connection()
                             ^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/engine/base.py:3299: in raw_connection
    return self.pool.connect()
           ^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:445: in connect
    return _ConnectionFairy._checkout(self)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:1324: in _checkout
    fairy = _ConnectionRecord.checkout(pool)
            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:709: in checkout
    rec = pool._do_get()
          ^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/impl.py:176: in _do_get
    with util.safe_reraise():
venv/lib/python3.11/site-packages/sqlalchemy/util/langhelpers.py:166: in __exit__
    raise exc_value.with_traceback(exc_tb)
venv/lib/python3.11/site-packages/sqlalchemy/pool/impl.py:174: in _do_get
    return self._create_connection()
           ^^^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:386: in _create_connection
    return _ConnectionRecord(self)
           ^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:671: in __init__
    self.__connect()
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:939: in __connect
    with util.safe_reraise():
venv/lib/python3.11/site-packages/sqlalchemy/util/langhelpers.py:166: in __exit__
    raise exc_value.with_traceback(exc_tb)
venv/lib/python3.11/site-packages/sqlalchemy/pool/base.py:931: in __connect
    )._exec_w_sync_on_first_run(self.dbapi_connection, self)
      ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
venv/lib/python3.11/site-packages/sqlalchemy/event/attr.py:500: in _exec_w_sync_on_first_run
    self(*args, **kw)
venv/lib/python3.11/site-packages/sqlalchemy/event/attr.py:514: in __call__
    fn(*args, **kw)
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

dbapi_conn = <sqlite3.Connection object at 0x7fa45d23e0>
_connection_record = <sqlalchemy.pool.base._ConnectionRecord object at 0x7fa464c750>

    def _aplicar_pragmas(dbapi_conn, _connection_record) -> None:
        """Callback invocado a cada nova conexão DBAPI.
    
        Configura os PRAGMAs necessários:
        - WAL: leitores não bloqueiam o escritor e escrita sobrevive a quedas.
        - synchronous=NORMAL: boa proteção com melhor desempenho que FULL.
        - foreign_keys=ON: necessário para ON DELETE CASCADE/SET NULL funcionar.
        - busy_timeout=5000: espera até 5 s antes de lançar 'database is locked'.
        """
        cur = dbapi_conn.cursor()
>       cur.execute("PRAGMA journal_mode=WAL")
E       sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) attempt to write a readonly database
E       (Background on this error at: https://sqlalche.me/e/21/e3q8)

src/database.py:26: OperationalError
---------------------------- Captured stderr setup -----------------------------
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> d4aea48333b7, first_version
=============================== warnings summary ===============================
tests/test_esquema.py: 11 warnings
  /home/pi/github/acq-service-rasp-labensol/venv/lib/python3.11/site-packages/alembic/config.py:604: DeprecationWarning: No path_separator found in configuration; falling back to legacy splitting on spaces, commas, and colons for prepend_sys_path.  Consider adding path_separator=os to Alembic config.
    util.warn_deprecated(

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ============================
FAILED tests/test_config.py::test_db_path_sempre_absoluto - AssertionError: assert False
FAILED tests/test_esquema.py::test_leitor_recusa_escrita - sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) attempt to writ...
================== 2 failed, 17 passed, 11 warnings in 21.77s ==================
(venv) pi@labensol:~/github/acq-service-rasp-labensol $ 

```
