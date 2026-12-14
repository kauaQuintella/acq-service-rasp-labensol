# Sistema de aquisição de medidas de osciloscópio: documento mestre do projeto

> **Versão do documento:** 1.0 (29/10/2026)
> **Público:** desenvolvedores humanos e LLMs que vão implementar, revisar ou manter o projeto.
> **Idioma do projeto:** português (documentação, nomes de domínio, mensagens). Termos técnicos consagrados ficam em inglês.

---

## 0. Como usar este documento

**Para LLMs e desenvolvedores novos:** leia as seções 1 a 6 inteiras antes de escrever qualquer código. As seções 7 a 12 são a especificação. A seção 14 é o plano de implementação, e cada fase tem critérios de aceite. A seção 16 lista regras que **não devem ser quebradas** sem aprovação explícita do responsável pelo projeto.

**Legenda de status** (usada no registro de decisões e ao longo do texto):

| Tag | Significado |
|---|---|
| `[DECIDIDO]` | Decisão confirmada pelo responsável do projeto. Não alterar sem pedir |
| `[PADRÃO]` | Proposta adotada como padrão e não contestada. Seguir, mas pode ser revista com justificativa |
| `[ABERTO]` | Ainda não decidido. **Pergunte antes de assumir** |
| `[A CONFIRMAR]` | Fato técnico a ser verificado no instrumento ou no manual (não invente) |

**Hierarquia de fontes da verdade:** (1) este documento para decisões e comportamento; (2) `src/models.py` e as migrações do Alembic para o esquema físico; (3) o manual de programação da série Tektronix TDS2000C para comandos SCPI. Se o código divergir deste documento, ou o documento está desatualizado ou o código está errado: **resolva e atualize o documento**.

**Documento complementar:** `esquema_banco_sqlite.md` detalha o esquema (colunas, índices, consultas, exemplo completo). Este documento resume o essencial dele.

---

## 1. Contexto e problema

Um laboratório usa um **osciloscópio digital Tektronix TDS 2024C** ligado por USB a uma **Raspberry Pi 3**. A aquisição é feita hoje por scripts Python isolados (PyVISA/SCPI) que medem uma grandeza (Vpp do CH1) e gravam em CSV.

Problemas:

1. **Só os desenvolvedores conseguem executar** os scripts (terminal na Pi, achar o CSV depois).
2. **São scripts, não um programa modular**: conexão, lógica de medição, gravação e saída estão misturadas em uma função `main`. Não há como acrescentar interface, mais medidas ou banco de dados sem reescrever.
3. **Não há visualização**: os dados só aparecem no terminal e em arquivos CSV soltos.

## 2. Objetivo

Transformar o script em um sistema que **o professor opera sozinho, do computador dele (Linux), pelo navegador, dentro da rede do laboratório**:

- Iniciar e parar experimentos com um clique.
- Ver as medidas **ao vivo** em um gráfico.
- Buscar, abrir, **comparar** e **resumir** (média, máximo, mínimo) experimentos salvos.
- **Exportar CSV** sempre que quiser.
- Ter dados organizados (SQLite) e um sistema que **sobrevive a quedas de energia** e se recupera sozinho.
- Deixar uma base modular para quem vier depois (mais medidas, outros canais, outros instrumentos).

### Fora do escopo (por enquanto)

- Captura ou visualização de **forma de onda**. O professor confirmou que só precisa de medidas escalares.
- Exposição à internet, autenticação e HTTPS.
- Mais de um instrumento simultâneo.
- Docker, PostgreSQL, filas externas (Redis, RabbitMQ), frameworks de frontend com etapa de build.
- Usar templates prontos de FastAPI (foram avaliados e descartados).

---

## 3. Ambiente e restrições

| Item | Valor |
|---|---|
| Computador | Raspberry Pi 3 (Rev 1.2), 906 MiB de RAM (~768 MiB disponíveis em repouso), swap de 512 MiB |
| Armazenamento | Cartão SD de 14 GB (~6,5 GB livres). Sensível a desgaste e a queda de energia |
| Temperatura | ~50 °C em repouso |
| Instrumento | Tektronix **TDS 2024C** (4 canais), USB. IDN: `TEKTRONIX,TDS 2024C,C042765,CF:91.1CT FV:v24.26` |
| Recurso VISA | `USB0::1689::934::C042765::0::INSTR` (serial **C042765**) |
| Biblioteca VISA | PyVISA com backend `@py` (pyvisa-py) |
| Rede | Laboratório, sem exposição externa. O professor acessa a Pi pelo IP ou nome na rede local |
| Usuário final | Professor (não desenvolvedor), PC com Linux, navegador |
| Equipe | Uma pessoa mais LLMs; o projeto deve ser compreensível para pessoas futuras |
| Relógio | A Pi **não tem relógio com bateria**. Sem NTP, o horário após um boot pode estar errado |
| Energia | Pode cair sem aviso (alguém puxa o cabo) |

**Consequências de projeto:** pouca RAM e CPU (evitar Docker e processos pesados), escrita em SD com cuidado (lotes, WAL), tolerância a queda de energia e do cabo USB, e atenção ao relógio.

---

## 4. Estado de origem: os scripts atuais

Existem três arquivos: `meas_pyvisa.py` e `teste_pyvisa_update.py` (idênticos) e `teste_pyvisa.py` (o mais novo, com **um CSV por experimento** e tempo decorrido).

**Comportamento atual:**

1. Abre `ResourceManager("@py")`, lista recursos e usa `resources[0]`.
2. Configura: timeout 10000 ms, terminadores `\n`.
3. Consulta `*IDN?`.
4. Configura o osciloscópio e entra num laço infinito: dispara uma aquisição, espera terminar (polling a cada 0,1 s, timeout 30 s), lê o valor, grava uma linha no CSV, espera 0,2 s.
5. Termina com Ctrl+C.

**Comandos SCPI em uso (confirmados funcionando):**

```text
*CLS
HEADER OFF
SELECT:CH1 ON
ACQUIRE:MODE SAMPLE
ACQUIRE:STOPAFTER SEQUENCE
MEASU:IMM:SOURCE CH1
MEASU:IMM:TYPE PK2PK
ACQUIRE:STATE ON            # dispara uma aquisição única (sequence)
ACQUIRE:STATE?              # "0" quando terminou; poll a cada 0,1 s
MEASU:IMM:VAL?              # valor da medida imediata
*IDN?
```

**Fraquezas que o novo sistema deve corrigir:**

| Fraqueza | Correção |
|---|---|
| Timestamp tirado ao salvar e truncado em segundos (várias linhas com o mesmo horário) | Um timestamp por aquisição, com milissegundos, tirado ao fim da aquisição |
| Tempo inicial como atributo de função (`salvar_csv.tempo_inicio`) | O tempo pertence ao experimento/segmento |
| Preso até 30 s esperando trigger, sem reagir à parada | Espera em passos curtos, checando um evento de parada |
| Após timeout, a aquisição não é cancelada no osciloscópio | Enviar `ACQUIRE:STATE OFF` e rearmar |
| `resources[0]` | Identificar o instrumento pelo **serial** |
| Unidade fixa em "V" | Ler a unidade do osciloscópio |
| Nenhuma tolerância a falha de conexão | Reconexão automática e retomada |
| CSV como armazenamento | SQLite como fonte da verdade, CSV derivado |
| Medida única fixa (CH1, PK2PK) | Lista de medidas configurável, com whitelist |

---

## 5. Visão geral da solução

Dois programas independentes na mesma Pi, ligados por um **banco SQLite** (dados) e por um **canal de comandos** (controle):

```text
┌─ Serviço de aquisição ────────────────┐        ┌─ Camada web (fase seguinte) ───────┐
│ dono único do osciloscópio (PyVISA)   │        │ FastAPI + uvicorn (1 worker)       │
│ ÚNICO escritor do SQLite              │───────►│ lê o SQLite em modo somente leitura│
│ recebe comandos em JSON (ZeroMQ)      │◄───────│ envia comandos ao serviço          │
└────────────────┬──────────────────────┘ comandos│ serve a página e o ao vivo (WS)    │
                 │ USB                            └───────────────┬────────────────────┘
                 ▼                                                │ HTTP / WebSocket
           Osciloscópio                                  Navegador do professor
```

**Fluxo de dados:**

1. O serviço adquire, mede e grava no SQLite (em lote, ~1 s).
2. O FastAPI consulta o SQLite (`id > último visto`, a cada ~200 ms) e empurra as novas medidas ao navegador por WebSocket. O "ao vivo" e o histórico são o **mesmo caminho**.
3. Comandos (`iniciar`, `parar` etc.) vão do FastAPI ao serviço pelo canal de comandos.
4. CSV é gerado pelo FastAPI a partir do banco, sob demanda.

**Por que dois processos:** reiniciar ou atualizar a interface web não derruba um experimento longo em andamento. O custo de RAM/CPU é pequeno (o trabalho é quase só espera de I/O). O custo real é a complexidade de um canal de comandos.

**Por que o ao vivo vem do SQLite e não de uma fila em memória:** quem abre a página no meio do experimento (ou dá F5) já vê o histórico completo; não há emenda entre histórico e fluxo ao vivo nem fila por conexão. Latência de ~0,5 s é imperceptível a poucos Hz.

---

## 6. Registro de decisões

### Produto e escopo

| ID | Decisão | Status |
|---|---|---|
| D-01 | O professor opera pelo **navegador**, sem instalar nada | `[DECIDIDO]` |
| D-02 | Somente **medidas escalares**; sem forma de onda | `[DECIDIDO]` |
| D-03 | Uma medida por ciclo no início, mas modelo e protocolo prontos para **várias** | `[DECIDIDO]` |
| D-04 | Acesso apenas na rede do laboratório; sem autenticação por ora | `[DECIDIDO]` |
| D-05 | O professor precisa de: comparar experimentos no mesmo gráfico, buscar por nome/data/observação, exportar CSV, ver resumo (média, máximo, mínimo) | `[DECIDIDO]` |
| D-06 | Cada experimento registra **responsável** (obrigatório) e **observação** livre. Sem tags nem campo de "amostra" | `[DECIDIDO]` |

### Arquitetura

| ID | Decisão | Status |
|---|---|---|
| D-10 | **Dois processos**: serviço de aquisição e FastAPI | `[DECIDIDO]` |
| D-11 | Construir primeiro o serviço de aquisição; o FastAPI vem depois, **na mesma Pi** | `[DECIDIDO]` |
| D-12 | Ao vivo **pelo SQLite** (polling) | `[DECIDIDO]` |
| D-13 | **Escritor único**: só o serviço de aquisição escreve no banco; o FastAPI lê (somente leitura) e pede alterações por comando | `[DECIDIDO]` |
| D-14 | Dados trafegam entre os componentes em **JSON** | `[DECIDIDO]` |
| D-15 | Canal de comandos: **ZeroMQ REQ/REP** via `ipc://` (alternativa aceitável: socket Unix com JSON por linha) | `[PADRÃO]` |
| D-16 | Repositório próprio, sem Docker; sem usar templates de FastAPI como base | `[DECIDIDO]` |
| D-17 | PyVISA é bloqueante: roda em **thread**, nunca como tarefa asyncio | `[PADRÃO]` |

### Dados

| ID | Decisão | Status |
|---|---|---|
| D-20 | **SQLite** com WAL e `synchronous=NORMAL` | `[DECIDIDO]` |
| D-21 | **SQLAlchemy 2.x + Pydantic** (sem SQLModel) e **Alembic** para migrações | `[DECIDIDO]` |
| D-22 | Esquema com 5 tabelas: `experimentos`, `segmentos`, `series`, `medidas`, `eventos` | `[DECIDIDO]` |
| D-23 | **CSV só sob demanda**, gerado do banco; sem CSV espelho durante o experimento | `[PADRÃO]` |
| D-24 | Formatos de CSV: **longo** (padrão, compatível com os CSVs atuais) e **largo** (opcional) | `[PADRÃO]` |
| D-25 | Gravação em **lote** (~1 s ou N linhas, o que vier primeiro), configurável | `[PADRÃO]` |
| D-26 | Tempos em **milissegundos inteiros (UTC)** + `t_exp_s` (linha do tempo do experimento) | `[PADRÃO]` |

### Comportamento

| ID | Decisão | Status |
|---|---|---|
| D-30 | **Só o comando Parar finaliza** um experimento. Queda de energia, reinício do serviço ou cabo solto o deixam `em_andamento` | `[DECIDIDO]` |
| D-31 | Após queda de energia, o **mesmo experimento continua**, com a **lacuna marcada** (novo segmento) | `[DECIDIDO]` |
| D-32 | Esperar trigger é um **subestado normal**, não um erro | `[DECIDIDO]` |
| D-33 | Cabo USB solto ou osciloscópio desligado: **aguardar e retomar sozinho** quando voltar | `[DECIDIDO]` |
| D-34 | A cada segmento, guardar um **retrato da configuração do osciloscópio** e **avisar** se mudou em relação ao anterior | `[DECIDIDO]` |
| D-35 | Aviso quando o disco passar de **~80%** (rearma abaixo de 75%) | `[DECIDIDO]` |
| D-36 | Validar fontes (`CH1`–`CH4`) e tipos de medida contra **whitelist** | `[PADRÃO]` |
| D-37 | Proteção contra repetição de falha: após 10 falhas de retomada seguidas sem nenhuma medida gravada, o experimento vira `erro` | `[PADRÃO]` |
| D-38 | `iniciar` exige instrumento conectado (senão `INSTRUMENTO_INDISPONIVEL`) | `[PADRÃO]` |

### Camada web e operação

| ID | Decisão | Status |
|---|---|---|
| D-40 | FastAPI com **um único worker** uvicorn, sem `--reload` em produção | `[PADRÃO]` |
| D-41 | Frontend em **HTML + JavaScript puro + Chart.js**, servido como arquivos estáticos pelo FastAPI. Se pesar, trocar por uPlot. Sem etapa de build na Pi | `[PADRÃO]` |
| D-42 | O time aceita escrever JavaScript | `[DECIDIDO]` |
| D-43 | Um **operador por vez** pode iniciar/parar; os demais ficam em modo somente visualização | `[PADRÃO]` |
| D-44 | Serviços em **systemd**, logs em **journald** | `[PADRÃO]` |
| D-45 | Cartão SD em modo somente leitura (overlay) e banco em disco externo: **mais tarde**, como endurecimento | `[PADRÃO]` |
| D-46 | Estrutura do repositório conforme a seção 13 | `[DECIDIDO]` |

### Em aberto

| ID | Tema | Status |
|---|---|---|
| O-01 | Comandos SCPI exatos e campos do **retrato** do osciloscópio (TDS2000C) | `[A CONFIRMAR]` |
| O-02 | Lista de **tipos de medida** aceitos. Hoje só `PK2PK` está validado. Pelo que se lembra, a série oferece `FREQUENCY`, `MEAN`, `PERIOD`, `PHASE`, `PK2PK`, `CRMS`, `MINIMUM`, `MAXIMUM`, `RISE`, `FALL`, `PWIDTH`, `NWIDTH` | `[A CONFIRMAR]` |
| O-03 | Valor **sentinela** de medição inválida (Tektronix costuma devolver `9.9E37`). Recomendação: não gravar, registrar evento `MEDIDA_INVALIDA` | `[A CONFIRMAR]` |
| O-04 | Leitura da **unidade** da medida imediata (`MEASU:IMM:UNI?` ou equivalente) | `[A CONFIRMAR]` |
| O-05 | **Fuso horário do CSV**: UTC ou local da Pi (os CSVs atuais usam hora local) | `[ABERTO]` |
| O-06 | Limite **crítico de disco** (~95%) que pare a gravação antes de encher | `[ABERTO]` |
| O-07 | Verificação **periódica** da configuração do osciloscópio dentro de um segmento (30–60 s) | `[ABERTO]` (fora do escopo inicial) |
| O-08 | Política de **retenção**/limpeza de dados antigos (hoje só aviso de disco) | `[ABERTO]` |
| O-09 | Versão do Python na Pi e versões exatas das dependências a fixar | `[ABERTO]` |
| O-10 | Nome de rede da Pi (mDNS, ex.: `scope.local`) | `[ABERTO]` |
| O-11 | Detalhes finais da API REST da camada web (seção 10) | `[ABERTO]` |

---

## 7. Serviço de aquisição

### 7.1 Responsabilidades

Conectar e configurar o osciloscópio; rodar ciclos de medição; gravar no SQLite (único escritor); registrar eventos; guardar o retrato da configuração; monitorar o disco; responder a comandos; retomar experimentos após falhas. **Não conhece HTTP nem navegador.**

### 7.2 Componentes

| Componente | Responsabilidade |
|---|---|
| **Instrumento** (interface) | `conectar`, `desconectar`, `configurar_medida`, `adquirir` (dispara e espera), `ler_medida`, `ler_unidade`, `ler_retrato`, `idn`. Implementações: driver TDS2000C e `FakeInstrumento` (simulador para testes) |
| **Loop de aquisição** | Thread própria. Executa o ciclo de medição (7.4) |
| **Escritor** | Thread única que consome uma fila, grava em lote e executa as operações de escrita pedidas pelos comandos |
| **Servidor de comandos** | Thread/loop que recebe mensagens JSON (ZeroMQ REP) e as despacha |
| **Monitor** | Verifica o uso do disco a cada ~60 s |
| **Relógio** (abstração) | `agora_utc_ms()` e `monotonico_s()`. Permite testes determinísticos |

### 7.3 Estados

```text
DESCONECTADO ──► PRONTO ◄──► MEDINDO ──► PARANDO ──► PRONTO
       ▲            │            │
       └────────────┴────────────┘   (perda do instrumento)
ERRO: falha interna não recuperável (ex.: banco inacessível ou migração incompatível)
```

- **`desconectado`**: sem instrumento; o serviço tenta conectar em segundo plano (espera crescente de 2 s até 10 s).
- **`pronto`**: instrumento conectado, sem experimento ativo.
- **`medindo`**: há um experimento `em_andamento`. Subestados:
  - `adquirindo`: ciclos em andamento.
  - `aguardando_trigger`: osciloscópio armado, sem sinal de trigger (normal).
  - `aguardando_instrumento`: instrumento ausente; o experimento continua aberto e o serviço tenta reconectar.
- **`parando`**: transitório; o último lote está sendo gravado.
- **`erro`**: o serviço não consegue operar; exige intervenção.

Os subestados vivem apenas no `status`, não no banco.

**Matriz de comandos por estado:**

| Estado | Aceita |
|---|---|
| `desconectado` / `erro` | `status`, `listar_recursos`, `conectar`, `atualizar_experimento`, `apagar_experimento` |
| `pronto` | `status`, `iniciar`, `desconectar`, `atualizar_experimento`, `apagar_experimento` |
| `medindo` | `status`, `parar`, `atualizar_experimento`, `apagar_experimento` (apenas de outro experimento) |
| `parando` | `status` |

Qualquer outro caso devolve `ESTADO_INVALIDO`.

### 7.4 Ciclo de medição

```text
repetir enquanto o experimento estiver ativo:
  1. se o evento de parada estiver sinalizado → sair
  2. enviar ACQUIRE:STATE ON
  3. esperar terminar, em passos de ~0,1 s, checando o evento de parada,
     até timeout_aquisicao_s:
       - consulta ACQUIRE:STATE? (resposta "0" = terminou)
       - timeout de trigger → subestado aguardando_trigger (evento só na transição),
         enviar ACQUIRE:STATE OFF e voltar ao passo 1
  4. ao terminar: tirar UM timestamp (ts_utc_ms, e t_exp_s via relógio monotônico)
  5. para cada medida configurada: ajustar MEASU:IMM:SOURCE/TYPE, ler o valor;
     na 1ª passagem do experimento, ler também a unidade
  6. descartar valores inválidos (ver O-03), registrando evento
  7. enfileirar o ciclo para o escritor; pausar intervalo_s
```

**Regras:**
- Todas as medidas lidas da **mesma aquisição** compartilham `ciclo`, `ts_utc_ms` e `t_exp_s`.
- O evento `AGUARDANDO_TRIGGER` é registrado **uma vez ao entrar** na espera e `TRIGGER_RECEBIDO` ao sair. Nunca a cada timeout.
- `intervalo_s` é a pausa entre ciclos (o período real = tempo de aquisição + pausa). O `t_exp_s` guarda o tempo verdadeiro.
- **Timeout do PyVISA:** curto, na faixa de 1 a 3 s (o script atual usa 10 s). Depois de um timeout, uma resposta tardia pode ser lida como resposta da consulta seguinte: limpar o buffer (`clear()` do recurso) ou reconectar. Timeouts repetidos viram perda do instrumento.
- **Parada responsiva:** nenhuma espera pode bloquear mais que ~0,1–3 s sem checar o evento de parada.

### 7.5 Concorrência

| Thread | Função |
|---|---|
| Principal | Sinais (SIGTERM/SIGINT) e servidor de comandos |
| Aquisição | Fala com o osciloscópio |
| Escritor | **Único** a escrever no SQLite |
| Monitor | Disco |

Comunicação por `queue.Queue` e `threading.Event`. O estado compartilhado do serviço fica atrás de um `threading.Lock`. Comandos que alteram o banco (`iniciar`, `parar`, `atualizar_experimento`, `apagar_experimento`) são enviados à fila do escritor como operações e devolvem o resultado por um `concurrent.futures.Future`, para ficarem **serializados com as medidas**. Antes de responder `parar`, o escritor faz o flush do último lote.

### 7.6 Retomada e falhas

**Segmentos.** Um segmento é um trecho contínuo de medição com configuração conhecida do osciloscópio. Quando abrem e fecham:

| Evento | Efeito |
|---|---|
| `iniciar` | Abre o 1º segmento (`inicio`) |
| Cabo USB solto ou osciloscópio desligado | Fecha com `instrumento_perdido` |
| Instrumento volta (mesma execução do serviço) | Abre outro (`reconexao`) |
| A Pi cai e liga de novo | O segmento aberto ficou sem fim; no boot é fechado com `queda` e abre outro (`retomada`) |
| Serviço reiniciado ou parado normalmente (SIGTERM) | Fecha com `servico_encerrado` (horário real), **sem encerrar o experimento**; ao subir, abre outro (`retomada`) |
| `parar` | Fecha com `parada`; o experimento vira `finalizado` |

**Procedimento ao subir o serviço:**

1. Abrir o banco e conferir a revisão do Alembic (aplicar migrações pendentes).
2. Se existir experimento `em_andamento`:
   1. Se houver segmento aberto (`fim_utc_ms IS NULL`): fechá-lo com `motivo_fim='queda'`, com `fim_utc_ms` = horário da última medida do experimento (ou o início do segmento, se não houve medidas).
   2. Conectar ao instrumento, com espera crescente. Enquanto isso, subestado `aguardando_instrumento`. O tempo de ausência faz parte da lacuna.
   3. Ao conectar: ler o retrato, calcular lacuna e deslocamento (seção 8.3), abrir o segmento (`retomada`) e gravar o evento `RETOMADO` **numa transação**.
   4. Reaplicar a configuração de medida e entrar no laço (`aguardando_trigger` ou `adquirindo`).
3. Se não existir: ficar em `pronto` (ou `desconectado`, se o instrumento estiver ausente).

**Proteção contra repetição de falha (D-37):** se a retomada falhar 10 vezes seguidas sem gravar nenhuma medida, o experimento vira `erro` (`motivo_erro` preenchido), evento `ERRO_RETOMADA`.

**Se o instrumento sumir durante a execução:** fechar o segmento (`instrumento_perdido`), evento `INSTRUMENTO_PERDIDO`, subestado `aguardando_instrumento`. Ao voltar: reabrir o recurso (identificado pelo **serial**), `*CLS`, reaplicar configuração, ler o retrato, abrir segmento `reconexao`, evento `INSTRUMENTO_RECUPERADO`. **O experimento nunca é encerrado automaticamente.**

### 7.7 Retrato da configuração do osciloscópio

- Lido **uma vez por segmento**, nunca dentro do ciclo.
- Guardado como JSON campo a campo: canais ligados, vertical de cada canal (escala, acoplamento, ponta de prova, posição), horizontal (escala, posição), trigger (modo, fonte, inclinação, nível, holdoff) e aquisição (modo, médias). Os comandos e campos exatos são `[A CONFIRMAR]` (O-01).
- Comparado com o segmento anterior do mesmo experimento. `MEASU:IMM:SOURCE/TYPE` ficam de fora, porque o próprio serviço os reescreve a cada ciclo.
- Se mudou: `config_osc_mudou=1`, evento `CONFIG_OSC_MUDOU` (nível `aviso`) listando as diferenças (ex.: "CH1 escala: 1 V/div → 2 V/div"), indicador no `status`. **Não bloqueia a medição.**
- Limitação aceita: só detecta mudanças **entre** segmentos (ver O-07).
- Se a leitura falhar: `config_osc_json = NULL`, `config_osc_mudou = NULL`, evento de aviso. O segmento abre mesmo assim.

### 7.8 Disco

A cada ~60 s o monitor mede o uso da partição dos dados. Ao cruzar 80%, grava `DISCO_80` (nível `aviso`); rearma abaixo de 75%. O `status` expõe `disco_usado_pct`. O limite crítico (O-06) está em aberto.

### 7.9 Relógio

A Pi não tem relógio com bateria. A cada segmento o serviço registra `relogio_sincronizado` (consultando `timedatectl`) e o `boot_id` (`/proc/sys/kernel/random/boot_id`). O tempo dentro de um segmento usa o **relógio monotônico**, que independe do horário real.

---

## 8. Banco de dados

### 8.1 Configuração

SQLite com WAL. PRAGMAs **por conexão**, configurados em um evento de conexão do SQLAlchemy (não uma vez só):

```python
from sqlalchemy import event

@event.listens_for(engine, "connect")
def _pragmas(dbapi_conn, _):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.execute("PRAGMA foreign_keys=ON")   # sem isto, ON DELETE CASCADE não funciona
    cur.execute("PRAGMA busy_timeout=5000")
    cur.close()
```

- **Leitor (FastAPI):** URL `sqlite:///file:/caminho/labensol.db?mode=ro&uri=true`, transações curtas, nunca escreve. Em WAL, o processo leitor precisa de permissão de escrita na **pasta** do banco (arquivos `-wal` e `-shm`); rodar como o mesmo usuário do serviço.
- **Escritor:** uma única thread; `BEGIN` padrão basta (um só escritor). Gravação das medidas em lote pelo Core (`insert()` com lista de dicionários, `executemany`), sem criar um objeto ORM por linha.
- **Migrações:** Alembic, com `render_as_batch=True` (o `ALTER TABLE` do SQLite é limitado). O serviço de aquisição aplica as migrações ao subir; o FastAPI confere a revisão e recusa-se a subir se for incompatível. Em `alembic/env.py`: importar os modelos (para o autogenerate) e ler a URL do banco do `config.py`.
- **Consultas analíticas** (baldes para o gráfico, pivô do CSV largo) podem usar `text()` ou expressões do Core. Misturar é normal.

### 8.2 Esquema (referência de desenho)

O código-fonte do esquema é `src/models.py`. O DDL abaixo é a **referência de desenho** que ele deve seguir:

```sql
CREATE TABLE experimentos (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  nome            TEXT NOT NULL,
  responsavel     TEXT NOT NULL,
  observacao      TEXT,
  estado          TEXT NOT NULL CHECK (estado IN ('em_andamento','finalizado','erro')),
  motivo_erro     TEXT,
  inicio_utc_ms   INTEGER NOT NULL,
  fim_utc_ms      INTEGER,
  config_json     TEXT NOT NULL,
  instrumento_idn TEXT,
  versao_servico  TEXT
);
CREATE INDEX idx_exp_inicio ON experimentos (inicio_utc_ms DESC);
-- só um experimento ativo por vez (há um instrumento)
CREATE UNIQUE INDEX uma_ativa ON experimentos (estado) WHERE estado = 'em_andamento';

CREATE TABLE segmentos (
  id                   INTEGER PRIMARY KEY AUTOINCREMENT,
  experimento_id       INTEGER NOT NULL REFERENCES experimentos(id) ON DELETE CASCADE,
  numero               INTEGER NOT NULL,
  motivo_inicio        TEXT NOT NULL CHECK (motivo_inicio IN ('inicio','retomada','reconexao')),
  motivo_fim           TEXT CHECK (motivo_fim IN
                         ('parada','instrumento_perdido','servico_encerrado','queda')),
  inicio_utc_ms        INTEGER NOT NULL,
  fim_utc_ms           INTEGER,
  boot_id              TEXT NOT NULL,
  relogio_sincronizado INTEGER NOT NULL,
  deslocamento_s       REAL NOT NULL,
  lacuna_antes_s       REAL,
  config_osc_json      TEXT,
  config_osc_mudou     INTEGER,
  UNIQUE (experimento_id, numero)
);

CREATE TABLE series (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  experimento_id INTEGER NOT NULL REFERENCES experimentos(id) ON DELETE CASCADE,
  fonte          TEXT NOT NULL,
  tipo           TEXT NOT NULL,
  rotulo         TEXT NOT NULL,
  unidade        TEXT,
  UNIQUE (experimento_id, fonte, tipo)
);

CREATE TABLE medidas (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  experimento_id INTEGER NOT NULL REFERENCES experimentos(id) ON DELETE CASCADE,
  segmento_id    INTEGER NOT NULL REFERENCES segmentos(id)    ON DELETE CASCADE,
  serie_id       INTEGER NOT NULL REFERENCES series(id)       ON DELETE CASCADE,
  ciclo          INTEGER NOT NULL,
  ts_utc_ms      INTEGER NOT NULL,
  t_exp_s        REAL    NOT NULL,
  valor          REAL    NOT NULL
);
CREATE INDEX idx_medidas_exp   ON medidas (experimento_id, id);   -- ao vivo / exportação
CREATE INDEX idx_medidas_serie ON medidas (serie_id, id);         -- resumo / comparação

CREATE TABLE eventos (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  experimento_id INTEGER REFERENCES experimentos(id) ON DELETE SET NULL,
  ts_utc_ms      INTEGER NOT NULL,
  nivel          TEXT NOT NULL CHECK (nivel IN ('info','aviso','erro')),
  codigo         TEXT NOT NULL,
  mensagem       TEXT
);
CREATE INDEX idx_eventos_exp ON eventos (experimento_id, id);
```

**Pontos essenciais** (detalhes em `esquema_banco_sqlite.md`):

- `AUTOINCREMENT` garante ids **nunca reaproveitados** (o cursor do ao vivo depende disso).
- `series` guarda fonte, tipo, rótulo e unidade **uma vez**; é o que permite várias medidas sem mudar o esquema. As séries são criadas em `iniciar`, na mesma transação que o experimento e o 1º segmento. O serviço garante `rotulo` único dentro do experimento.
- `experimento_id` repetido em `medidas` é desnormalização proposital (ao vivo sem `JOIN`). Só o escritor insere.
- Não há `CHECK` em `fonte`/`tipo`: a whitelist vive **no serviço** (e nos modelos Pydantic).
- `config_json` guarda a configuração de medida (lista de medidas, `intervalo_s`, `timeout_aquisicao_s`). `nome`, `responsavel` e `observacao` são colunas (buscáveis), não ficam no JSON.
- Estados do experimento: `em_andamento` → `finalizado` (só por `parar`) ou `erro`. Finais não voltam. Só `nome`, `observacao` e `responsavel` continuam editáveis.
- Apagar experimento: proibido enquanto `em_andamento`; `ON DELETE CASCADE` remove segmentos, séries e medidas; os eventos permanecem (`SET NULL`) e o serviço grava `EXPERIMENTO_APAGADO` com o nome. O arquivo não encolhe; `VACUUM` com o serviço parado devolve espaço.

### 8.3 Linha do tempo do experimento (`t_exp_s`)

O horário real pode estar errado após um boot e o relógio monotônico reinicia a cada boot. Para ter um eixo contínuo (gráficos, comparação):

```text
Dentro de um segmento:
  t_exp_s = deslocamento_s + (monotônico_agora − monotônico_do_início_do_segmento)

Ao abrir um segmento novo (retomada ou reconexão):
  t_ref_s   = maior t_exp_s das medidas do experimento
              (se não houver medidas: deslocamento_s do segmento anterior)
  ts_ref_ms = ts_utc_ms da última medida
              (se não houver: inicio_utc_ms do segmento anterior)

  lacuna_antes_s = (inicio_utc_ms do novo − ts_ref_ms) / 1000
                   somente se os horários forem comparáveis; senão NULL
  deslocamento_s = t_ref_s + (lacuna_antes_s ou 0)
```

- Horários **comparáveis**: ambos os segmentos têm `relogio_sincronizado = 1`, **ou** têm o mesmo `boot_id`. Se o resultado for negativo (a Pi costuma voltar com o relógio atrasado), a lacuna fica `NULL`.
- 1º segmento: `deslocamento_s = 0` e `lacuna_antes_s = 0`.
- **Exemplo:** o segmento 1 mede 100 s (última medida em `t_exp_s = 100,0`, às 14:01:40) e a Pi cai. Boot às 14:05:00 com relógio sincronizado: `lacuna_antes_s = 200`, `deslocamento_s = 300`; uma medida 2 s depois do início do segmento 2 tem `t_exp_s = 302`. Com relógio não sincronizado: `lacuna_antes_s = NULL`, `deslocamento_s = 100`, a mesma medida tem `t_exp_s = 102`.
- **Gráficos:** quebrar a linha em cada fronteira de segmento (`deslocamento_s` dos segmentos 2 em diante); no caso de lacuna `NULL`, indicar duração desconhecida.
- Limitação conhecida: se o NTP ajustar o relógio **dentro** de um boot, `ts_utc_ms` anteriores ao ajuste podem ficar deslocados. O `t_exp_s` não é afetado.

### 8.4 Eventos: catálogo de códigos

| Código | Nível | Quando |
|---|---|---|
| `SERVICO_INICIADO` | info | O serviço subiu (sem experimento associado) |
| `INICIADO` | info | Experimento criado |
| `PARADO` | info | Parar acionado |
| `RETOMADO` | info | Segmento de retomada aberto; a mensagem informa a lacuna |
| `AGUARDANDO_TRIGGER` | info | Entrou em espera de trigger (**só na transição**) |
| `TRIGGER_RECEBIDO` | info | Saiu da espera de trigger |
| `INSTRUMENTO_PERDIDO` | aviso | Cabo solto ou osciloscópio desligado |
| `INSTRUMENTO_RECUPERADO` | info | Instrumento voltou |
| `CONFIG_OSC_MUDOU` | aviso | O retrato difere do segmento anterior |
| `MEDIDA_INVALIDA` | aviso | Leitura sentinela descartada (com limite de frequência) |
| `DISCO_80` | aviso | Uso do disco passou de ~80% |
| `ERRO_RETOMADA` | erro | Falha ao retomar; após 10 seguidas, o experimento vira `erro` |
| `EXPERIMENTO_APAGADO` | info | Experimento removido |

### 8.5 Consultas de referência

**Ao vivo** (o FastAPI repete a cada ~200 ms, guardando o último `id`):

```sql
SELECT m.id, m.ciclo, m.ts_utc_ms, m.t_exp_s, m.valor,
       s.id AS serie_id, s.rotulo, s.unidade
FROM medidas m JOIN series s ON s.id = m.serie_id
WHERE m.experimento_id = :exp AND m.id > :ultimo_id
ORDER BY m.id LIMIT 1000;
```

**Histórico reduzido** (máximo/mínimo por faixa de tempo, preserva picos):

```sql
SELECT CAST(t_exp_s / :largura_s AS INTEGER) AS balde,
       MIN(t_exp_s) AS t0, MIN(valor) AS vmin, MAX(valor) AS vmax, AVG(valor) AS vmed
FROM medidas WHERE serie_id = :serie
GROUP BY balde ORDER BY balde;
```

**Resumo (sem tabela própria):**

```sql
SELECT s.rotulo, s.unidade, COUNT(*) AS n,
       AVG(m.valor) AS media, MIN(m.valor) AS minimo, MAX(m.valor) AS maximo
FROM medidas m JOIN series s ON s.id = m.serie_id
WHERE m.experimento_id = :exp GROUP BY s.id;
```

**Busca** (`:q` = `'%texto%'`; o `LIKE` do SQLite ignora maiúsculas apenas em ASCII, então "Ação" ≠ "ação"; use texto normalizado se isso incomodar):

```sql
SELECT id, nome, responsavel, inicio_utc_ms, estado FROM experimentos
WHERE (nome LIKE :q OR observacao LIKE :q OR responsavel LIKE :q)
  AND inicio_utc_ms BETWEEN :de_ms AND :ate_ms
ORDER BY inicio_utc_ms DESC LIMIT 50 OFFSET :deslocamento;
```

**CSV longo** (compatível com os CSVs atuais; UTC, ver O-05 para o fuso):

```sql
SELECT strftime('%Y-%m-%dT%H:%M:%f', m.ts_utc_ms / 1000.0, 'unixepoch') AS data_hora,
       m.t_exp_s AS tempo_decorrido_s, s.rotulo AS medida, m.valor, s.unidade
FROM medidas m JOIN series s ON s.id = m.serie_id
WHERE m.experimento_id = :exp ORDER BY m.id;
```

**CSV largo:** uma linha por ciclo e uma coluna por série; consulta montada em Python com `MAX(CASE WHEN serie_id = :sN THEN valor END) AS "<rotulo>"` e `GROUP BY ciclo`. Nome do arquivo: `medidas_<rotulo>_AAAA-MM-DD_HH-MM-SS.csv`. Exportações grandes devem usar *streaming* (`yield_per`), por causa da RAM.

---

## 9. Protocolo de comandos (serviço de aquisição)

**Transporte:** ZeroMQ REQ/REP em `ipc:///tmp/labensol-acq.sock` (configurável), mensagens JSON UTF-8. O cliente (FastAPI ou CLI de teste) deve usar **timeout (~5 s)** e recriar o socket se a resposta não vier (padrão *lazy pirate*), porque um REQ trava se a resposta se perde.

**Envelope:**

```json
{"v":1, "id":"7f3a", "cmd":"iniciar", "params":{ }}
{"v":1, "id":"7f3a", "ok":true,  "result":{ }}
{"v":1, "id":"7f3a", "ok":false, "error":{"codigo":"ESTADO_INVALIDO","mensagem":"...","detalhes":{}}}
```

**Comandos:**

| Comando | Parâmetros | Resultado |
|---|---|---|
| `status` | nenhum | Ver "Status" abaixo |
| `listar_recursos` | nenhum | Lista de recursos VISA |
| `conectar` | `recurso?` | `idn` |
| `desconectar` | nenhum | nenhum |
| `iniciar` | configuração do experimento | `experimento_id` |
| `parar` | nenhum | `experimento_id`, `amostras`, `estado_final` |
| `atualizar_experimento` | `id`, `nome?`, `observacao?`, `responsavel?` | experimento atualizado |
| `apagar_experimento` | `id` | nenhum |

Gerar CSV **não** é comando: o FastAPI faz isso lendo o banco.

**Configuração do experimento (parâmetro de `iniciar`):**

```json
{
  "nome": "Teste filtro RC",
  "responsavel": "Maria",
  "observacao": "R=1k, C=100nF",
  "medidas": [{"fonte": "CH1", "tipo": "PK2PK", "rotulo": "Vpp_CH1"}],
  "intervalo_s": 0.2,
  "timeout_aquisicao_s": 30,
  "instrumento": null
}
```

- `medidas` é **lista** desde já (hoje com um item).
- `instrumento` é reservado para escala, trigger e canais; na v1 só aceita `null`.
- Campos desconhecidos são **rejeitados** (`PARAMETRO_INVALIDO`), para erros de digitação não passarem despercebidos.
- `fonte` ∈ {`CH1`..`CH4`}; `tipo` ∈ whitelist (O-02). **Nunca** repassar texto livre ao instrumento.
- `responsavel` e `nome` obrigatórios e não vazios.

**Status:**

```json
{
  "estado": "medindo",
  "subestado": "aguardando_trigger",
  "experimento_id": 12,
  "segmento_atual": 2,
  "amostras": 345,
  "instrumento": {"conectado": true, "idn": "TEKTRONIX,TDS 2024C,C042765,..."},
  "config_osc_mudou": true,
  "disco_usado_pct": 41.2,
  "relogio_sincronizado": true,
  "ultimo_erro": null,
  "versao_servico": "0.1.0"
}
```

**Regras de comportamento:**

- `parar` é **idempotente**: se já está parado, responde `ok`.
- `iniciar` **não** é idempotente: se já está medindo, devolve `ESTADO_INVALIDO`. Responde assim que o experimento é criado e o laço armado, sem esperar a primeira medida.
- `parar` responde **depois** que o laço terminou e o último lote foi gravado.
- Todo comando que escreve no banco passa pela thread escritora.

**Códigos de erro:** `JSON_INVALIDO`, `COMANDO_DESCONHECIDO`, `PARAMETRO_INVALIDO`, `ESTADO_INVALIDO`, `NAO_ENCONTRADO`, `INSTRUMENTO_INDISPONIVEL`, `ERRO_INSTRUMENTO`, `ERRO_INTERNO`.

---

## 10. Camada web (fase seguinte)

> Os detalhes desta seção são `[PADRÃO]`/`[ABERTO]` (O-11). Sirvam de ponto de partida.

### 10.1 FastAPI

Um único worker uvicorn, sem `--reload` em produção. Conexão do banco em modo somente leitura. Rotas `def` (rodam em threadpool); o laço do WebSocket chama as consultas via `asyncio.to_thread` para não bloquear o laço de eventos. Comunicação com o serviço via cliente ZeroMQ com timeout.

**REST (proposta):**

| Método e rota | Função |
|---|---|
| `GET /api/status` | Repassa o `status` do serviço |
| `POST /api/experimentos` | `iniciar` |
| `POST /api/experimentos/atual/parar` | `parar` |
| `GET /api/experimentos?q=&de=&ate=&pagina=` | Busca e listagem |
| `GET /api/experimentos/{id}` | Detalhe |
| `PATCH /api/experimentos/{id}` | `atualizar_experimento` |
| `DELETE /api/experimentos/{id}` | `apagar_experimento` |
| `GET /api/experimentos/{id}/series` | Séries do experimento |
| `GET /api/experimentos/{id}/segmentos` | Segmentos (para quebrar o gráfico) |
| `GET /api/experimentos/{id}/eventos` | Eventos |
| `GET /api/experimentos/{id}/medidas?serie=&pontos=` | Medidas **reduzidas** para o número de pontos pedido |
| `GET /api/experimentos/{id}/resumo` | Média, máximo, mínimo por série |
| `GET /api/experimentos/{id}/export.csv?formato=longo\|largo` | CSV por *streaming* |
| `WS /ws/ao-vivo` | Medidas novas, status e eventos |

**Mensagens do WebSocket** (horários ISO 8601 UTC com milissegundos e `Z`, convertidos dos inteiros do banco):

```json
{"tipo":"medidas","experimento_id":12,"itens":[
  {"id":9001,"ciclo":345,"ts":"2026-10-29T14:03:22.418Z","t_exp_s":69.12,
   "serie_id":30,"rotulo":"Vpp_CH1","valor":3.12,"unidade":"V"}]}
{"tipo":"status","estado":"medindo","subestado":"aguardando_trigger", "...":"..."}
{"tipo":"evento","nivel":"aviso","codigo":"CONFIG_OSC_MUDOU","mensagem":"..."}
```

Ao conectar, o cliente recebe primeiro o histórico do experimento ativo (reduzido) e depois as medidas novas.

### 10.2 Frontend

HTML + JavaScript puro + **Chart.js**, servido como arquivos estáticos pelo FastAPI. Desligar animações e limitar a janela exibida em experimentos longos; se pesar, trocar por uPlot. Se um dia entrar framework, o **build é feito no PC**, nunca na Pi.

**Telas previstas:**

1. **Ao vivo/controle**: formulário de início (nome, responsável, observação, medida), botões Iniciar/Parar, gráfico ao vivo, estado e subestado.
2. **Experimentos**: lista com busca por texto e data.
3. **Detalhe**: gráfico, resumo (média, máximo, mínimo), eventos, segmentos, exportar CSV.
4. **Comparar**: sobrepor séries de experimentos diferentes no eixo `t_exp_s`.

**Comportamentos:**

- Banner de aviso para: `DISCO_80`, `config_osc_mudou`, `aguardando_trigger`, `aguardando_instrumento`.
- Quebrar a linha do gráfico nas fronteiras de segmento.
- Um operador por vez (D-43): os demais ficam em modo somente visualização.
- Responsivo, em tema claro/escuro.

---

## 11. Operação na Raspberry Pi

- **Dois serviços systemd:** `labensol-acquisition.service` (com `Restart=on-failure`, `RestartSec` e limite de reinícios) e, depois, `labensol-web.service`. Rodam como o mesmo usuário (`pi`). Logs via `journalctl`.
- **Parada limpa:** o serviço trata SIGTERM, fecha o segmento com `servico_encerrado` e faz flush do último lote.
- **USB:** provavelmente é necessária uma regra **udev** para o usuário acessar o osciloscópio sem `sudo` (vendor `0x0699` = 1689, product `0x03A6` = 934, o que corresponde ao recurso `USB0::1689::934::...`). Também é necessário `pyusb`/`libusb` para o backend `@py`. `[A CONFIRMAR]` na Pi.
- **Dados:** caminho do banco em `DB_PATH` (padrão de desenvolvimento: `./data/labensol.db`). Em produção, preferir disco externo (D-45).
- **Backup com o serviço rodando:** `sqlite3 labensol.db ".backup copia.db"` (ou `VACUUM INTO`). **Não** copiar o `.db` com `cp` enquanto há escrita (o conteúdo recente pode estar só no `-wal`).
- **Endurecimento posterior:** overlay file system somente leitura (`raspi-config`) com o banco em partição/disco separado e gravável; mDNS (avahi) para acessar por nome.
- **Estimativa de tamanho** (a validar): ~80 bytes/linha de `medidas` com os índices; a 5 medidas/s, ~30–40 MB/dia por série. Com ~6,5 GB livres, são meses de uma série contínua; várias séries multiplicam.

### Configuração (`.env`)

Variáveis propostas (`[PADRÃO]`; `.env.example` deve ser mantido em dia):

| Variável | Exemplo | Descrição |
|---|---|---|
| `DB_PATH` | `./data/labensol.db` | Banco SQLite |
| `VISA_BACKEND` | `@py` | Backend do PyVISA |
| `INSTRUMENT_SERIAL` | `C042765` | Serial do osciloscópio |
| `VISA_TIMEOUT_MS` | `2000` | Timeout do PyVISA (faixa de 1–3 s) |
| `COMMAND_ENDPOINT` | `ipc:///tmp/labensol-acq.sock` | Canal de comandos |
| `BATCH_INTERVAL_S` | `1.0` | Intervalo do lote |
| `BATCH_MAX_ROWS` | `50` | Máximo de linhas por lote |
| `RECONNECT_BACKOFF_MIN_S` / `_MAX_S` | `2` / `10` | Espera crescente de reconexão |
| `RESUME_MAX_FAILURES` | `10` | Proteção contra repetição de falha |
| `DISK_WARN_PCT` | `80` | Aviso de disco |
| `LOG_LEVEL` | `INFO` | Nível de log |

---

## 12. Dependências

| Pacote | Uso |
|---|---|
| `pyvisa`, `pyvisa-py`, `pyusb` | Comunicação com o osciloscópio |
| `sqlalchemy>=2` | Acesso ao banco |
| `alembic` | Migrações |
| `pydantic>=2`, `pydantic-settings` | Validação (protocolo, configuração) e leitura do `.env` |
| `pyzmq` | Canal de comandos |
| `fastapi`, `uvicorn` | Camada web (fase seguinte) |
| `pytest` | Testes |

Fixar **versões exatas** no `requirements.txt` (O-09). Confirmar a versão do Python na Pi (3.10 ou superior recomendado). Não adicionar dependências novas sem aprovação.

---

## 13. Estrutura do repositório

**Atual** (validada): `alembic/`, `data/`, `docs/` (com `database/`, `brainstorm/` etc.), `src/` (`__init__.py`, `config.py`, `database.py`, `models.py`), `tests/`, `venv/`, `.env`, `.env.example`, `.gitignore`, `alembic.ini`, `README.md`, `requirements.txt`.

> Nota: a pasta atual está nomeada `scr` e deve ser renomeada para `src`.

**Alvo** (`[PADRÃO]`; ajustar conforme a implementação avança):

```text
src/
  __init__.py
  config.py            # configuração a partir do .env (pydantic-settings)   [existe]
  database.py          # engine, sessões, PRAGMAs                            [existe]
  models.py            # tabelas SQLAlchemy                                  [existe]
  schemas.py           # modelos Pydantic: config do experimento, comandos, respostas
  repo.py              # acesso ao banco (criar_experimento, gravar_lote, ...)
  relogio.py           # abstração de relógio (UTC e monotônico)
  instrumento/
    base.py            # interface Instrumento
    tds2000c.py        # driver real
    fake.py            # simulador (senoide + ruído, sem trigger, desconexões, inválidos)
  aquisicao/
    servico.py         # máquina de estados e orquestração
    laco.py            # ciclo de medição (thread)
    escritor.py        # thread escritora (lotes e operações)
    retrato.py         # leitura e comparação do retrato do osciloscópio
    disco.py           # monitor de disco
  ipc/
    protocolo.py       # envelope, comandos, erros (Pydantic)
    servidor.py        # REP no serviço
    cliente.py         # REQ com timeout (usado pelo FastAPI e pela CLI de teste)
  api/                 # FastAPI (fase 5)
  web/                 # frontend estático (fase 6)
  main_aquisicao.py    # ponto de entrada do serviço
tests/
alembic/
docs/
```

**Convenções:**

- Nomes de domínio em português (`experimento`, `segmento`, `serie`, `medida`, `evento`); termos técnicos padrão em inglês.
- `models.py` só contém tabelas; **modelos Pydantic ficam em `schemas.py`** e nunca se usa a mesma classe para tabela e API.
- O restante do código **não toca em SQLAlchemy diretamente**: usa `repo.py`.
- Tempos no banco sempre em milissegundos inteiros UTC; conversão para ISO só na borda da API.
- Toda lógica dependente de tempo usa o `relogio.py` (testável).

---

## 14. Plano de implementação

Princípio: **validar o que depende do hardware cedo** e construir tudo o mais com o `FakeInstrumento`, de modo que quase nada seja bloqueado por acesso ao laboratório. Cada fase termina com critérios de aceite verificáveis.

### Fase 0: Fundação e verificações no instrumento

**Objetivo:** repositório pronto e dúvidas técnicas respondidas com dados reais.

Tarefas:
- [ ] Renomear `scr` → `src`; criar `pyproject.toml` (pacote instalável com `pip install -e .`); revisar `.gitignore` (venv, `.env`, `data/` incluindo `-wal`/`-shm`, `docs/.obsidian`, `docs/.trash`).
- [ ] Revisar `src/models.py` contra a seção 8.2: índice parcial `uma_ativa`, `CHECK`s, `UNIQUE`s, índices, `ON DELETE CASCADE`/`SET NULL`, `AUTOINCREMENT` (`sqlite_autoincrement=True`).
- [ ] Configurar o Alembic (`env.py`: importar modelos, URL do `config.py`, `render_as_batch=True`); gerar a migração inicial; testar `upgrade`/`downgrade` num banco novo.
- [ ] Configurar os PRAGMAs por evento de conexão em `database.py`; teste que confirma `foreign_keys=1` e `journal_mode=wal` em cada conexão.
- [ ] **Spike no osciloscópio** (script descartável, resultados em `docs/spikes/`):
  - Tempo de um ciclo completo (disparo + espera + leitura) por USB, com e sem sinal; taxa real de medidas por segundo.
  - Lista de tipos de medida aceitos e comando para a **unidade** (O-02, O-04).
  - Comportamento com medida inválida / sem sinal (valor sentinela, O-03).
  - Comportamento de `ACQUIRE:STATE?` e de `ACQUIRE:STATE OFF` em espera de trigger.
  - Comandos para ler o **retrato** (O-01) e quais campos são estáveis.
  - O que o `pyvisa-py` faz ao desconectar/reconectar o USB (exceções, necessidade de reabrir o recurso, `clear()` após timeout).
  - Regra udev e permissões do usuário na Pi.

**Aceite:** `alembic upgrade head` cria o esquema; teste de esquema passa; relatório do spike preenche as pendências O-01 a O-04 (ou registra por que não).

### Fase 1: Núcleo sem hardware

**Objetivo:** modelos, validação, acesso a dados e simulador, tudo testado.

Tarefas:
- [ ] `schemas.py`: configuração do experimento (com `Literal`/`Enum` para fontes e tipos), envelope e comandos do protocolo, respostas, status. Rejeitar campos extras (`extra="forbid"`).
- [ ] `relogio.py` com implementação real e falsa.
- [ ] `repo.py`: `criar_experimento` (experimento + séries + 1º segmento em uma transação), `gravar_lote` (Core, executemany), `abrir_segmento`/`fechar_segmento` (com o cálculo de lacuna e deslocamento da seção 8.3), `registrar_evento`, `finalizar_experimento`, `buscar_experimento_ativo`, `atualizar_experimento`, `apagar_experimento`, consultas de leitura (seção 8.5).
- [ ] `instrumento/base.py` (interface) e `instrumento/fake.py` com modos configuráveis: sinal normal, sem trigger, desconexão/reconexão, valor inválido, mudança de configuração.
- [ ] Testes (`pytest`, banco SQLite temporário):
  - cálculo de `t_exp_s`/lacuna nos casos da seção 8.3 (sincronizado, mesmo boot, não sincronizado, negativo);
  - `uma_ativa` recusa segundo experimento ativo;
  - cascata ao apagar; eventos permanecem;
  - lote grava e `id > último` devolve apenas o novo;
  - validação rejeita fonte, tipo ou campo desconhecido.

**Aceite:** `pytest` verde; cobertura dos cenários da seção 8.3.

### Fase 2: Serviço de aquisição (com instrumento simulado)

**Objetivo:** o serviço completo funcionando contra o `FakeInstrumento`.

Tarefas:
- [ ] Máquina de estados e subestados (7.3) e matriz de comandos.
- [ ] Laço de aquisição (7.4) com evento de parada, `aguardando_trigger` (eventos só na transição), descarte de inválidos.
- [ ] Thread escritora com lotes (intervalo e máximo), operações via `Future`, flush no `parar`.
- [ ] Retrato: leitura, comparação, `CONFIG_OSC_MUDOU` (usando o fake).
- [ ] Monitor de disco e `DISCO_80` (injetando o valor nos testes).
- [ ] Servidor ZeroMQ (REP) e `cliente.py` (REQ com timeout e recriação do socket); CLI de teste (`status`, `iniciar`, `parar`, ...).
- [ ] Retomada no boot (7.6), tratamento de SIGTERM, proteção contra repetição de falha.
- [ ] Reconexão com espera crescente.

**Aceite (cenários, automatizados quando possível):**
1. Iniciar → medir → parar: experimento `finalizado`, segmento fechado com `parada`.
2. `kill -9` no meio: ao subir, o experimento segue `em_andamento`, o segmento anterior fecha com `queda`, abre `retomada`, `t_exp_s` contínuo e evento `RETOMADO`.
3. SIGTERM: segmento fecha com `servico_encerrado` e o experimento segue aberto; ao subir, retoma.
4. Fake sem trigger: subestado `aguardando_trigger`, **um** evento de entrada e **um** de saída.
5. Fake desconecta e reconecta: segmentos `instrumento_perdido` → `reconexao`, experimento nunca encerrado.
6. Fake com configuração alterada: `CONFIG_OSC_MUDOU` e `config_osc_mudou=1`.
7. 10 falhas de retomada seguidas: experimento vira `erro`.
8. `parar` repetido não dá erro; `iniciar` duplo devolve `ESTADO_INVALIDO`.
9. Parada responde em menos de ~3 s mesmo esperando trigger.

### Fase 3: Driver real (TDS 2024C)

**Objetivo:** o serviço medindo com o osciloscópio de verdade.

Tarefas:
- [ ] `instrumento/tds2000c.py` implementando a interface com os comandos confirmados no spike; identificação pelo **serial**; timeouts (1–3 s) e tratamento de resposta tardia; `ACQUIRE:STATE OFF` em timeout de trigger.
- [ ] Whitelist de tipos de medida definida a partir do manual (O-02); leitura da unidade; descarte de sentinela.
- [ ] Mapeamento de exceções do PyVISA/USB para "instrumento perdido".
- [ ] Retrato com os campos reais.

**Aceite (no laboratório, na Pi):**
- 1 h de medição contínua sem erro, com gráfico de conferência dos dados.
- Desconectar e reconectar o cabo USB: o serviço retoma sozinho, com os segmentos corretos.
- Cortar a energia da Pi no meio: o experimento retoma sozinho no boot.
- Mudar a escala no painel e reiniciar o serviço: aviso `CONFIG_OSC_MUDOU`.

### Fase 4: Operação na Pi

Tarefas:
- [ ] Unidade systemd do serviço (`Restart=on-failure`, `RestartSec`, limite de reinícios), usuário `pi`, `EnvironmentFile`.
- [ ] Regra udev, permissões da pasta de dados (e do `-wal`/`-shm` para o leitor).
- [ ] Ambiente de produção (`.env`, versões fixas, `pip install -e .`).
- [ ] Rotina de backup (`.backup`) e leitura do `journalctl`.
- [ ] Documento curto de operação para o professor e para a manutenção.

**Aceite:** reiniciar a Pi com um experimento em andamento e vê-lo retomado sem intervenção; logs legíveis no `journalctl`.

### Fase 5: FastAPI (leitura e comandos)

Tarefas:
- [ ] Engine somente leitura; verificação de revisão do Alembic ao subir.
- [ ] Cliente ZeroMQ com timeout; rotas REST (seção 10.1) validadas com modelos Pydantic.
- [ ] Redução de pontos (baldes) e *streaming* do CSV (longo e largo) com cabeçalhos corretos; definir o fuso (O-05).
- [ ] WebSocket de ao vivo (polling por `id` a cada ~200 ms via `asyncio.to_thread`), com histórico inicial reduzido.
- [ ] Controle de operador único (D-43).
- [ ] Unidade systemd do FastAPI (1 worker).
- [ ] Testes com `TestClient` e um serviço simulado.

**Aceite:** reiniciar o FastAPI durante um experimento não interrompe a aquisição; o CSV exportado de um experimento com segmentos é coerente com o banco.

### Fase 6: Frontend

Tarefas:
- [ ] Telas da seção 10.2 com HTML/JS puro e Chart.js.
- [ ] Gráfico ao vivo (janela deslizante, sem animação) e quebra de linha nas fronteiras de segmento.
- [ ] Banners de aviso, modo somente visualização, tema claro/escuro, layout responsivo.
- [ ] Comparação de experimentos no eixo `t_exp_s`.
- [ ] Teste de uso real com o professor; coletar ajustes.

**Aceite:** o professor consegue, sem ajuda, iniciar, acompanhar, parar, buscar, comparar e exportar.

### Fase 7: Endurecimento e extensões

Candidatas (em ordem de valor provável):
- [ ] Overlay file system + banco em disco externo (D-45); mDNS (O-10).
- [ ] Limite crítico de disco (O-06) e política de retenção (O-08).
- [ ] Verificação periódica da configuração do osciloscópio (O-07).
- [ ] Várias medidas por ciclo expostas na interface (o backend já suporta).
- [ ] Configuração de canais, escala e trigger pela interface (`instrumento` no protocolo).
- [ ] Autenticação e HTTPS, se o acesso sair do laboratório.

### Dependências entre fases

```text
Fase 0 ─► Fase 1 ─► Fase 2 ─► Fase 3 ─► Fase 4
              │                    └──────────────► Fase 5 ─► Fase 6 ─► Fase 7
              └─ (o spike da Fase 0 alimenta o driver da Fase 3)
```

As Fases 5 e 6 podem começar depois da 2 (contra o fake), mas a validação final depende da 3 e da 4.

### Estratégia de testes

- `pytest`, banco SQLite temporário por teste, relógio falso, `FakeInstrumento` com cenários.
- Testes de resiliência com processo real: `kill -9`, SIGTERM, desconexão simulada.
- Testes de integração do protocolo (cliente REQ ↔ servidor REP) em `ipc://` temporário.
- Verificações no hardware (Fase 3) documentadas e repetíveis (roteiro em `docs/`).

---

## 15. Riscos

| Risco | Mitigação |
|---|---|
| Taxa real de medidas menor que o esperado (USB, aquisição por sequência) | Spike da Fase 0; o design só exige poucos Hz |
| Desgaste do SD e perda de dados em queda | WAL, lotes de ~1 s (perde no máximo o último lote), disco externo depois |
| Relógio errado após boot sem NTP | `boot_id`, `relogio_sincronizado`, `t_exp_s` monotônico, lacuna `NULL` quando desconhecida |
| Resposta tardia do instrumento lida como resposta seguinte | `clear()` ou reconexão após timeout; timeouts curtos |
| Conflito de escrita no SQLite | Escritor único e fila |
| Dois operadores alterando a mesma medição | Um operador por vez (D-43) |
| Valores inválidos (sentinela) poluindo dados | Descarte e evento `MEDIDA_INVALIDA` (O-03) |
| Disco enchendo | Aviso a 80%; limite crítico em estudo (O-06) |
| Mudança silenciosa de escala após retomada | Retrato por segmento e aviso `CONFIG_OSC_MUDOU` |
| Dependências `0.0.x` ou versões soltas | Fixar versões exatas; isolar banco em `repo.py` |

---

## 16. Regras para quem desenvolve (humanos e LLMs)

**Não quebrar sem aprovação explícita:**

1. **Só o serviço de aquisição escreve no SQLite.** O FastAPI abre em modo somente leitura e pede alterações por comando.
2. **PyVISA roda em thread**, nunca em tarefa asyncio.
3. **Não fazer commit por medida.** Gravação em lote.
4. **Só o comando `parar` finaliza um experimento.** Nada mais encerra um experimento automaticamente, exceto o estado `erro` por falhas de retomada repetidas (D-37).
5. **Nunca repassar texto livre ao instrumento.** Fontes e tipos vêm da whitelist; não invente comandos SCPI. Se não estiver confirmado no manual ou no spike, trate como `[A CONFIRMAR]`.
6. **Tempos no banco em milissegundos inteiros UTC**; `t_exp_s` calculado como na seção 8.3.
7. **Não usar a mesma classe para tabela e para API.** Tabelas em `models.py`, Pydantic em `schemas.py`.
8. **Acesso ao banco só via `repo.py`.**
9. **Um único worker** do uvicorn; sem Docker, PostgreSQL ou frameworks de frontend com build na Pi.
10. **Lógica de tempo sempre pelo `relogio.py`** (testável).
11. Não registrar `AGUARDANDO_TRIGGER` a cada timeout (só na transição).
12. **Itens `[ABERTO]`: perguntar antes de assumir.** Itens `[A CONFIRMAR]`: verificar no instrumento ou no manual.

**Ao concluir uma tarefa:** escreva ou atualize os testes; se uma decisão mudou ou um item aberto foi resolvido, **atualize este documento** (registro de decisões, seção 6) e, se for o caso, o `esquema_banco_sqlite.md`.

---

## 17. Glossário

| Termo | Significado |
|---|---|
| **Experimento** | Uma execução de medição, do Iniciar ao Parar. Pode ter vários segmentos |
| **Segmento** | Trecho contínuo de medição com configuração do osciloscópio conhecida. Novo segmento após cada interrupção |
| **Série** | Uma grandeza medida (fonte + tipo), ex.: `CH1 PK2PK` |
| **Ciclo** | Uma aquisição do osciloscópio; gera uma linha de `medidas` por série |
| **Lacuna** | Tempo sem dados entre dois segmentos |
| **Retrato** | Cópia da configuração do osciloscópio (escala, trigger etc.) no início de um segmento |
| **`t_exp_s`** | Posição de uma medida na linha do tempo contínua do experimento, em segundos |
| **Trigger** | Condição de disparo da aquisição no osciloscópio. Sem sinal que a satisfaça, a aquisição fica esperando |
| **Medida imediata** | Medida calculada pelo osciloscópio (`MEASU:IMM`), ex.: pico a pico |
| **WAL** | *Write-Ahead Logging* do SQLite: leitores não bloqueiam o escritor e a escrita é resistente a queda |
| **Lote (batch)** | Grupo de medidas gravadas numa única transação |
| **SCPI** | Linguagem de comandos padrão de instrumentos |
