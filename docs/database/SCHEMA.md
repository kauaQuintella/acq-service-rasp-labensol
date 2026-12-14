# Esquema do banco de dados: serviço de aquisição (SQLite)

> **Versão do esquema:** 1 (`PRAGMA user_version = 1`)
> **Status:** proposta para revisão (27/10/2026)
> **Instrumento de referência:** Tektronix TDS 2024C (4 canais, USB, serial `C042765`)

---

## 1. Objetivo e princípios

Este documento descreve o banco SQLite usado pelo **serviço de aquisição** (rodando na Raspberry Pi) e lido pela futura camada web (FastAPI). Ele guarda experimentos de medições escalares (Vpp, média etc.), os trechos contínuos em que cada experimento rodou, e o registro de eventos.

Princípios que guiam o desenho:

1. **Escritor único.** Só o serviço de aquisição escreve no banco. O FastAPI lê em modo somente leitura e, para qualquer alteração (editar, apagar), manda um comando ao serviço.
2. **O banco é a fonte da verdade.** O CSV é sempre derivado dele, gerado sob demanda quando o professor pedir. Não há CSV gravado durante o experimento.
3. **Retomada automática.** Um experimento só termina quando o professor clica em **Parar**. Queda de energia, reinício do serviço ou cabo USB solto não o encerram: o serviço retoma sozinho e continua esperando dados.
4. **Tempo em duas camadas.** Cada medida guarda o horário UTC (`ts_utc_ms`) e a posição na linha do tempo do experimento (`t_exp_s`). A segunda é o eixo dos gráficos e permite comparar experimentos.
5. **Pronto para várias medidas.** Cada grandeza medida é uma linha em `series`. Hoje há uma por experimento, mas o esquema aceita várias sem mudar.
6. **Resiliência.** WAL, `synchronous=NORMAL` e gravação em lotes de cerca de 1 s.

---

## 2. Visão geral das tabelas

```
experimentos ──< segmentos      (trechos contínuos de medição)
     │
     ├──< series                (o que está sendo medido: CH1 PK2PK, CH2 MEAN...)
     │
     ├──< medidas >── segmentos
     │         └───── series
     │
     └──< eventos               (avisos, erros, marcos)
```

| Tabela | Pergunta que responde |
|---|---|
| `experimentos` | O que foi rodado, por quem e como terminou? |
| `segmentos` | Em quais períodos contínuos o experimento rodou, e como estava o osciloscópio em cada um? |
| `series` | Quais grandezas estão sendo medidas? |
| `medidas` | Quais foram os valores? |
| `eventos` | O que aconteceu no caminho? |

Legenda: `──<` = "um para muitos".

---

## 3. Configuração da conexão (PRAGMAs)

| PRAGMA | Valor | Persistente? | Por quê |
|---|---|---|---|
| `journal_mode` | `WAL` | Sim (fica no arquivo) | Leitores não bloqueiam o escritor; queda de energia no meio de uma escrita não corrompe o banco |
| `synchronous` | `NORMAL` | Não (por conexão) | Em WAL, evita esperar o cartão SD a cada commit. O risco é perder os últimos décimos de segundo, nunca corromper |
| `foreign_keys` | `ON` | Não (por conexão) | Sem isso, o SQLite ignora as chaves estrangeiras e o `ON DELETE CASCADE` não funciona |
| `busy_timeout` | `5000` | Não (por conexão) | Evita erro imediato `database is locked` em leitores |
| `user_version` | `1` | Sim | Versão do esquema, usada nas migrações (seção 12) |

```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous  = NORMAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
PRAGMA user_version = 1;
```

**Leitores (FastAPI):** abrir com `file:/caminho/labensol.db?mode=ro` (em Python: `sqlite3.connect(uri, uri=True)`). Em WAL, o leitor precisa dos arquivos `-wal` e `-shm` na mesma pasta, então o processo que lê deve rodar com permissão de escrita nessa **pasta** (mesmo usuário do serviço, por exemplo `pi`). Mantenha as transações de leitura curtas; uma leitura longa impede o checkpoint do WAL e o arquivo `-wal` cresce.

---

## 4. Tabelas

### 4.1 `experimentos`

Um registro por experimento, do clique em **Iniciar** até **Parar**.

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
```

| Coluna | Tipo | Descrição |
|---|---|---|
| `id` | INTEGER | Identificador. `AUTOINCREMENT` garante que um id **nunca é reaproveitado** depois de apagado |
| `nome` | TEXT | Nome dado pelo professor. Obrigatório e não vazio (validado pelo serviço) |
| `responsavel` | TEXT | Quem rodou o experimento. Obrigatório |
| `observacao` | TEXT | Texto livre, opcional |
| `estado` | TEXT | `em_andamento`, `finalizado` ou `erro` (ver abaixo) |
| `motivo_erro` | TEXT | Preenchido só quando `estado = 'erro'` |
| `inicio_utc_ms` | INTEGER | Início, em milissegundos desde 1970 (UTC) |
| `fim_utc_ms` | INTEGER | `NULL` enquanto `em_andamento`; preenchido em `finalizado` e `erro` |
| `config_json` | TEXT | Configuração da medição (lista de medidas, intervalo, timeout), ver exemplo abaixo |
| `instrumento_idn` | TEXT | Resposta de `*IDN?` na criação, ex.: `TEKTRONIX,TDS 2024C,C042765,...` |
| `versao_servico` | TEXT | Versão do serviço que criou o experimento (útil para depurar) |

**Estados e transições:**

```
         Iniciar            Parar
(nada) ───────────► em_andamento ───────► finalizado
                         │
                         │ retomada falhou muitas vezes seguidas
                         └──────────────► erro
```

- `finalizado` e `erro` são finais. Só `nome`, `observacao` e `responsavel` continuam editáveis (pelo comando `atualizar_experimento`).
- **`em_andamento` inclui esperar trigger e esperar o instrumento voltar.** Esses são *subestados* de execução e aparecem no `status` do serviço, não no banco.
- O índice parcial `uma_ativa` faz o próprio banco recusar um segundo experimento `em_andamento`, protegendo contra um bug no serviço.

**Por que `nome`, `responsavel` e `observacao` são colunas e não ficam dentro do JSON:** a busca por texto precisa deles indexáveis e consultáveis diretamente.

**Exemplo de `config_json`:**

```json
{
  "medidas": [
    {"fonte": "CH1", "tipo": "PK2PK", "rotulo": "Vpp_CH1"}
  ],
  "intervalo_s": 0.2,
  "timeout_aquisicao_s": 30
}
```

---

### 4.2 `segmentos`

Um **segmento** é um trecho contínuo de medição com uma configuração conhecida do osciloscópio. Um experimento tem um ou mais segmentos: um novo abre sempre que a medição recomeça depois de uma interrupção.

```sql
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
```

| Coluna | Descrição |
|---|---|
| `numero` | 1, 2, 3... dentro do experimento |
| `motivo_inicio` | `inicio` (clique em Iniciar), `retomada` (depois de queda ou reinício do serviço), `reconexao` (instrumento voltou durante a execução do serviço) |
| `motivo_fim` | `parada` (clique em Parar), `instrumento_perdido`, `servico_encerrado` (desligamento limpo), `queda` (a Pi caiu sem aviso). `NULL` enquanto aberto |
| `inicio_utc_ms`, `fim_utc_ms` | Horários UTC. `fim_utc_ms` é `NULL` enquanto o segmento está aberto |
| `boot_id` | Identificador do boot da Pi (lido de `/proc/sys/kernel/random/boot_id`). Segmentos do mesmo boot compartilham relógio |
| `relogio_sincronizado` | 1 se o relógio estava sincronizado (NTP) quando o segmento abriu, 0 caso contrário. A Pi não tem relógio com bateria |
| `deslocamento_s` | Onde o segmento começa na linha do tempo do experimento (seção 6) |
| `lacuna_antes_s` | Tempo sem dados entre o fim do segmento anterior e o início deste. `0` no 1º segmento; **`NULL` = desconhecida** |
| `config_osc_json` | "Retrato" das configurações do osciloscópio no início do segmento. `NULL` se a leitura falhou |
| `config_osc_mudou` | `NULL` no 1º segmento; `0` se igual ao segmento anterior; `1` se mudou |

**Quando um segmento abre e fecha:**

| Evento | Efeito |
|---|---|
| Professor clica em **Iniciar** | Abre o 1º (`inicio`) |
| Cabo USB solto ou osciloscópio desligado | Fecha com `instrumento_perdido` |
| Instrumento volta | Abre outro (`reconexao`) |
| Pi cai e liga de novo | O segmento aberto fica sem `fim`; no boot é fechado com `queda` e abre outro (`retomada`) |
| Serviço reiniciado ou parado normalmente | Fecha com `servico_encerrado` (horário real), **sem encerrar o experimento**; ao subir, abre outro (`retomada`) |
| Professor clica em **Parar** | Fecha com `parada`, e o experimento vira `finalizado` |

**O retrato do osciloscópio (`config_osc_json`):**

- Lido **uma vez por segmento**, nunca dentro do ciclo de medição.
- Guardado como JSON campo a campo (canais ligados, vertical de cada canal, horizontal, trigger, modo de aquisição) para permitir comparação campo a campo. Os campos e comandos exatos serão fixados depois de conferir o manual de programação da série TDS2000C.
- Comparado com o segmento anterior do mesmo experimento. A fonte e o tipo da medição imediata ficam de fora da comparação, porque o próprio serviço os reescreve a cada ciclo.
- Se algo mudou: `config_osc_mudou = 1`, evento `CONFIG_OSC_MUDOU` (nível `aviso`) listando as diferenças (ex.: "CH1 escala: 1 V/div → 2 V/div"). Não bloqueia a medição.
- Limitação: só detecta mudanças **entre** segmentos. Alguém girar o botão de escala durante um segmento não é visto.

---

### 4.3 `series`

Cada linha é uma grandeza medida em um experimento (uma combinação de fonte e tipo).

```sql
CREATE TABLE series (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  experimento_id INTEGER NOT NULL REFERENCES experimentos(id) ON DELETE CASCADE,
  fonte          TEXT NOT NULL,
  tipo           TEXT NOT NULL,
  rotulo         TEXT NOT NULL,
  unidade        TEXT,
  UNIQUE (experimento_id, fonte, tipo)
);
```

| Coluna | Descrição |
|---|---|
| `fonte` | `CH1` a `CH4` |
| `tipo` | Tipo da medida do osciloscópio (`PK2PK`, `MEAN`...). A lista aceita é uma whitelist **no serviço** |
| `rotulo` | Nome amigável (ex.: `Vpp_CH1`), usado no gráfico e no cabeçalho do CSV |
| `unidade` | `V`, `Hz`, `s`... Lida do osciloscópio na primeira passagem do experimento; `NULL` até lá |

**Regras:**
- As séries são criadas **uma vez**, em `iniciar`, a partir de `config.medidas`, na mesma transação que cria o experimento e o 1º segmento.
- O serviço garante que `rotulo` seja único dentro do experimento (o banco só garante `fonte` + `tipo` únicos), senão o CSV em formato largo teria colunas ambíguas.
- O banco **não** restringe `fonte` nem `tipo` com `CHECK`: a whitelist fica num só lugar (o serviço), que será atualizada conforme o instrumento.

**Por que uma tabela separada de `medidas`:** fonte, tipo, rótulo e unidade são guardados uma única vez, e não repetidos em cada linha de medida. Adicionar uma medida nova é adicionar uma linha aqui, sem alterar o esquema.

---

### 4.4 `medidas`

Cada valor lido do osciloscópio. É a tabela que mais cresce.

```sql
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
CREATE INDEX idx_medidas_exp   ON medidas (experimento_id, id);
CREATE INDEX idx_medidas_serie ON medidas (serie_id, id);
```

| Coluna | Descrição |
|---|---|
| `id` | Crescente e nunca reaproveitado. É o cursor do "ao vivo": o cliente guarda o último `id` visto e pede os maiores |
| `experimento_id` | **Desnormalizado de propósito** (já dedutível por `serie_id`): evita um `JOIN` na consulta do ao vivo. Só o escritor insere, então não há risco de inconsistência |
| `segmento_id` | Segmento em que a medida foi feita |
| `serie_id` | Qual grandeza |
| `ciclo` | Número da aquisição. 1, 2, 3... e **continua entre segmentos** do mesmo experimento |
| `ts_utc_ms` | Horário UTC da medida, tirado **ao fim da aquisição** |
| `t_exp_s` | Posição na linha do tempo do experimento, em segundos (seção 6). É o eixo X dos gráficos |
| `valor` | Valor medido, na unidade da série |

**Invariantes:**
- Medidas lidas da **mesma aquisição** compartilham `ciclo`, `ts_utc_ms` e `t_exp_s`. Com duas séries, cada ciclo gera duas linhas.
- Só o escritor insere. Nada é atualizado depois de gravado.

**Valores inválidos (a confirmar):** osciloscópios Tektronix costumam devolver um valor sentinela (`9.9E37`) quando uma medição não pode ser calculada. A proposta é que o serviço **não grave** esse valor, mantendo `valor NOT NULL`, e registre o evento `MEDIDA_INVALIDA` (com limite de frequência para não encher a tabela). É preciso confirmar o comportamento no TDS 2024C.

---

### 4.5 `eventos`

Registro de acontecimentos relevantes, para o professor ver o que ocorreu no meio de um experimento e para depuração.

```sql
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

- `experimento_id` pode ser `NULL` para eventos do serviço em geral (início do serviço, disco cheio).
- `ON DELETE SET NULL`: apagar um experimento não apaga seus eventos, que ficam como histórico. O serviço grava `EXPERIMENTO_APAGADO` com o nome na mensagem, para o rastro fazer sentido.

**Catálogo de códigos:**

| Código | Nível | Quando |
|---|---|---|
| `SERVICO_INICIADO` | info | O serviço subiu (sem experimento associado) |
| `INICIADO` | info | Experimento criado |
| `PARADO` | info | Professor clicou em Parar |
| `RETOMADO` | info | Segmento de retomada aberto; a mensagem informa a lacuna |
| `AGUARDANDO_TRIGGER` | info | Entrou em espera de trigger (**só na transição**, não a cada timeout) |
| `TRIGGER_RECEBIDO` | info | Saiu da espera de trigger |
| `INSTRUMENTO_PERDIDO` | aviso | Cabo solto ou osciloscópio desligado |
| `INSTRUMENTO_RECUPERADO` | info | Instrumento voltou |
| `CONFIG_OSC_MUDOU` | aviso | O retrato difere do segmento anterior |
| `MEDIDA_INVALIDA` | aviso | Leitura sentinela descartada (limitada em frequência) |
| `DISCO_80` | aviso | Uso do disco passou de ~80% (rearma abaixo de 75%) |
| `ERRO_RETOMADA` | erro | Falha ao retomar. Depois de muitas seguidas (proposta: 10), o experimento vira `erro` |
| `EXPERIMENTO_APAGADO` | info | Experimento removido |

---

## 5. Índices

| Índice                                 | Atende                                                             | Consulta típica                       |
| -------------------------------------- | ------------------------------------------------------------------ | ------------------------------------- |
| `idx_exp_inicio`                       | Listar experimentos do mais novo ao mais antigo e filtrar por data | `ORDER BY inicio_utc_ms DESC`         |
| `uma_ativa` (único parcial)            | Garantir um único experimento ativo                                | Restrição, não consulta               |
| `idx_medidas_exp (experimento_id, id)` | Ao vivo e exportação de CSV                                        | `WHERE experimento_id = ? AND id > ?` |
| `idx_medidas_serie (serie_id, id)`     | Resumo e dados para comparação por série                           | `WHERE serie_id = ?`                  |
| `idx_eventos_exp (experimento_id, id)` | Eventos de um experimento                                          | `WHERE experimento_id = ?`            |
| `UNIQUE` em `segmentos` e `series`     | Impedir duplicatas                                                 | Restrição                             |

Cada índice extra encarece a escrita. Estes dois índices em `medidas` são o mínimo para o ao vivo e para o resumo; não adicione outros sem medir.

---

## 6. Linha do tempo do experimento (`t_exp_s`)

**Problema:** o horário real pode estar errado após um boot (a Pi não tem relógio com bateria), e o relógio monotônico do serviço reinicia a cada boot. Mesmo assim, é preciso um eixo de tempo contínuo para gráficos e para sobrepor experimentos diferentes.

**Solução:**

```
Dentro de um segmento:
  t_exp_s = deslocamento_s + (relógio_monotônico_agora − relógio_monotônico_do_início_do_segmento)

Ao abrir um segmento novo (retomada ou reconexão):
  t_ref_s   = maior t_exp_s das medidas do experimento
              (se não houver medidas: deslocamento_s do segmento anterior)
  ts_ref_ms = ts_utc_ms da última medida
              (se não houver: inicio_utc_ms do segmento anterior)

  lacuna_antes_s = (inicio_utc_ms do novo − ts_ref_ms) / 1000
                   só se os horários forem comparáveis; senão NULL
  deslocamento_s = t_ref_s + (lacuna_antes_s ou 0)
```

**Quando os horários são "comparáveis":** os dois segmentos têm `relogio_sincronizado = 1`, **ou** os dois têm o mesmo `boot_id`. Se o cálculo der negativo (a Pi costuma voltar com o relógio atrasado), a lacuna fica `NULL`.

**Exemplo numérico:**

- Segmento 1 começa às 14:00:00 (sincronizado) e mede por 100 s. Última medida: `t_exp_s = 100,0`, às 14:01:40. A Pi cai.
- **Caso A, relógio sincronizado no boot (14:05:00):** `lacuna_antes_s = 200`, `deslocamento_s = 300`. A primeira medida, 2 s depois do início do segmento, tem `t_exp_s = 302`.
- **Caso B, relógio não sincronizado (hora errada):** `lacuna_antes_s = NULL`, `deslocamento_s = 100`. A primeira medida tem `t_exp_s = 102`. A linha do tempo "se fecha" sobre o buraco.

**Como a tela deve desenhar:** em cada fronteira de segmento (`deslocamento_s` dos segmentos 2 em diante), **quebrar a linha** do gráfico em vez de ligar os pontos. No caso B, mostrar que a duração da lacuna é desconhecida.

**Limitação conhecida:** se o NTP ajustar o relógio **dentro** de um boot, `ts_utc_ms` de medidas anteriores ao ajuste pode estar deslocado. O `t_exp_s` dentro do segmento não é afetado, porque usa o relógio monotônico.

---

## 7. Ciclo de vida e retomada

**Ao iniciar o serviço:**

1. Abrir o banco, conferir `user_version` e aplicar migrações pendentes.
2. Se existir experimento `em_andamento`:
   1. Se houver segmento aberto (`fim_utc_ms IS NULL`, ou seja, a Pi caiu): fechá-lo com `motivo_fim = 'queda'` e `fim_utc_ms` = horário da última medida (ou o início do segmento, se não houve medidas).
   2. Conectar ao instrumento, tentando de novo com espera crescente (2 s até 10 s). Enquanto isso, o `status` mostra `aguardando_instrumento`. O tempo de ausência faz parte da lacuna.
   3. Ao conectar: ler o retrato do osciloscópio, calcular lacuna e deslocamento (seção 6) e abrir o segmento (`retomada`) em **uma transação**, junto com o evento `RETOMADO`.
   4. Reaplicar a medição configurada e entrar no loop (subestado `aguardando_trigger` ou `medindo`).
3. Se não existir: ficar `PRONTO`.

**Durante a execução**, se o instrumento sumir, o serviço fecha o segmento (`instrumento_perdido`), registra o evento e passa a `aguardando_instrumento`, tentando reconectar. Ao voltar, abre um segmento `reconexao`.

**Subestados (só no `status`, não no banco):** `medindo`, `aguardando_trigger`, `aguardando_instrumento`.

**Proteção contra repetição de falha:** se a retomada falhar muitas vezes seguidas (proposta: 10) sem gravar nenhuma medida, o experimento vira `erro`, com `motivo_erro` preenchido, em vez de abrir segmentos indefinidamente.

---

## 8. Consultas úteis

**Ao vivo** (o FastAPI repete a cada ~200 ms, guardando o último `id`):

```sql
SELECT m.id, m.ciclo, m.ts_utc_ms, m.t_exp_s, m.valor,
       s.id AS serie_id, s.rotulo, s.unidade
FROM medidas m
JOIN series s ON s.id = m.serie_id
WHERE m.experimento_id = :exp AND m.id > :ultimo_id
ORDER BY m.id
LIMIT 1000;
```

**Histórico reduzido para gráfico** (máximo e mínimo por faixa de tempo, para o navegador receber poucos pontos e preservar os picos):

```sql
SELECT CAST(t_exp_s / :largura_s AS INTEGER) AS balde,
       MIN(t_exp_s) AS t0, MIN(valor) AS vmin, MAX(valor) AS vmax, AVG(valor) AS vmed
FROM medidas
WHERE serie_id = :serie
GROUP BY balde
ORDER BY balde;
```

`largura_s` = duração total ÷ número de pixels disponíveis.

**Fronteiras de segmento** (para quebrar o gráfico e marcar mudanças de configuração):

```sql
SELECT numero, motivo_inicio, deslocamento_s, lacuna_antes_s, config_osc_mudou
FROM segmentos
WHERE experimento_id = :exp
ORDER BY numero;
```

**Resumo de um experimento** (calculado sob demanda, sem tabela própria):

```sql
SELECT s.rotulo, s.unidade,
       COUNT(*) AS n, AVG(m.valor) AS media, MIN(m.valor) AS minimo, MAX(m.valor) AS maximo
FROM medidas m
JOIN series s ON s.id = m.serie_id
WHERE m.experimento_id = :exp
GROUP BY s.id;
```

**Busca de experimentos** (`:q` = `'%texto%'`):

```sql
SELECT id, nome, responsavel, inicio_utc_ms, estado
FROM experimentos
WHERE (nome LIKE :q OR observacao LIKE :q OR responsavel LIKE :q)
  AND inicio_utc_ms BETWEEN :de_ms AND :ate_ms
ORDER BY inicio_utc_ms DESC
LIMIT 50 OFFSET :deslocamento;
```

O `LIKE` do SQLite só ignora maiúsculas e minúsculas em **ASCII**. "Ação" e "ação" são tratadas como diferentes. Se isso incomodar, normalize o texto (sem acentos, minúsculo) numa coluna de busca ou use FTS5.

**Exportação CSV, formato longo** (compatível com os CSVs atuais). O exemplo sai em UTC; para o fuso local da Pi, acrescente o modificador `'localtime'` ao `strftime`:

```sql
SELECT strftime('%Y-%m-%dT%H:%M:%f', m.ts_utc_ms / 1000.0, 'unixepoch') AS data_hora,
       m.t_exp_s  AS tempo_decorrido_s,
       s.rotulo   AS medida,
       m.valor,
       s.unidade
FROM medidas m
JOIN series s ON s.id = m.serie_id
WHERE m.experimento_id = :exp
ORDER BY m.id;
```

**Exportação CSV, formato largo** (uma linha por ciclo, uma coluna por série). As colunas dependem das séries do experimento, então a consulta é montada em Python:

```sql
SELECT m.ciclo, MIN(m.ts_utc_ms) AS ts_utc_ms, MIN(m.t_exp_s) AS t_exp_s,
       MAX(CASE WHEN m.serie_id = :s1 THEN m.valor END) AS "Vpp_CH1",
       MAX(CASE WHEN m.serie_id = :s2 THEN m.valor END) AS "Media_CH2"
FROM medidas m
WHERE m.experimento_id = :exp
GROUP BY m.ciclo
ORDER BY m.ciclo;
```

**Eventos de um experimento:**

```sql
SELECT ts_utc_ms, nivel, codigo, mensagem
FROM eventos
WHERE experimento_id = :exp
ORDER BY id;
```

---

## 9. Regras de escrita e leitura

**Escrita (só o serviço de aquisição):**
- Uma única thread escritora, alimentada por uma fila. O loop de aquisição **nunca** espera o disco.
- Medidas em lote: a cada ~1 s ou N registros, o que vier primeiro. Uma transação (`BEGIN IMMEDIATE`), `executemany`, commit. O intervalo é configurável.
- Comandos que escrevem (`iniciar`, `parar`, `atualizar_experimento`, `apagar_experimento`) passam pela **mesma** thread, para ficarem serializados com as medidas.
- Criar experimento, séries e 1º segmento é **uma transação só**. Retomada (fechar segmento, abrir o novo, gravar o evento) também.
- Em caso de queda de energia, perde-se no máximo o último lote ainda em memória (~1 s). O banco permanece íntegro.

**Leitura (FastAPI):**
- Conexão `mode=ro`, `busy_timeout`, transações curtas. Nunca escreve.
- O ao vivo é por *polling* do SQLite (`id > último visto`). A latência fica em torno de 0,5 s (lote de ~1 s mais o intervalo de consulta).

**Apagar um experimento:**
- Proibido enquanto estiver `em_andamento` (regra do serviço).
- `ON DELETE CASCADE` remove segmentos, séries e medidas (exige `foreign_keys = ON`). Apagar milhões de linhas na Pi pode levar alguns segundos.
- O arquivo **não encolhe** depois: o espaço livre é reaproveitado. Para devolver espaço ao sistema, rode `VACUUM` com o serviço parado.

---

## 10. Exemplo completo

Experimento 12: duas séries (CH1 PK2PK e CH2 MEAN), uma queda de energia e uma mudança de escala. Horários em ISO para leitura (no banco são milissegundos inteiros).

**`experimentos`**

| id | nome | responsavel | observacao | estado | inicio |
|---|---|---|---|---|---|
| 12 | Teste filtro RC | Maria | R=1k, C=100nF | em_andamento | 2026-10-27 14:00:00 |

**`series`**

| id | experimento_id | fonte | tipo | rotulo | unidade |
|---|---|---|---|---|---|
| 30 | 12 | CH1 | PK2PK | Vpp_CH1 | V |
| 31 | 12 | CH2 | MEAN | Media_CH2 | V |

**`segmentos`**

| numero | motivo_inicio | motivo_fim | inicio | fim | boot_id | sinc. | deslocamento_s | lacuna_antes_s | config_osc_mudou |
|---|---|---|---|---|---|---|---|---|---|
| 1 | inicio | queda | 14:00:00 | 14:01:40 | a1 | 1 | 0 | 0 | NULL |
| 2 | retomada | NULL | 14:05:00 | NULL | b7 | 1 | 300 | 200 | 1 |

**`medidas`** (ciclos 1 e 2 do segmento 1, e um ciclo do segmento 2)

| ciclo | série | ts_utc | t_exp_s | valor |
|---|---|---|---|---|
| 1 | 30 | 14:00:03.100 | 3,10 | 3,12 |
| 1 | 31 | 14:00:03.100 | 3,10 | 1,10 |
| 2 | 30 | 14:00:03.580 | 3,58 | 3,15 |
| 2 | 31 | 14:00:03.580 | 3,58 | 1,09 |
| ... | ... | ... | ... | ... |
| 480 | 30 | 14:05:02.050 | 302,05 | 6,31 |
| 480 | 31 | 14:05:02.050 | 302,05 | 2,18 |

**`eventos`**

| ts | nivel | codigo | mensagem |
|---|---|---|---|
| 14:00:00 | info | INICIADO | |
| 14:00:00 | info | AGUARDANDO_TRIGGER | |
| 14:00:03 | info | TRIGGER_RECEBIDO | |
| 14:05:00 | info | RETOMADO | lacuna de 200 s após queda |
| 14:05:01 | aviso | CONFIG_OSC_MUDOU | CH1 escala: 1 V/div → 2 V/div |

---

## 11. Decisões de design e alternativas descartadas

| Decisão | Motivo | Alternativa descartada |
|---|---|---|
| `series` separada de `medidas` | Metadados uma vez só; mais medidas sem mudar o esquema | Colunas fixas por canal/tipo (rígido) ou tudo achatado em `medidas` (repete texto em cada linha) |
| Tempos em milissegundos inteiros | Ordenação e faixas de data simples; mesma unidade em todas as tabelas | Texto ISO (mistura de formatos causa bugs de comparação) |
| `t_exp_s` gravado em cada medida | Eixo único para gráfico e comparação, sem recalcular | Calcular na consulta a partir de segmentos (lento e complexo) |
| `experimento_id` repetido em `medidas` | Ao vivo sem `JOIN` | Normalização estrita |
| CSV só sob demanda | Uma única fonte da verdade; sem segundo caminho de escrita que possa divergir | CSV espelho durante o experimento |
| WAL + `synchronous=NORMAL` + lotes de ~1 s | Íntegro em queda de energia, leve para o SD, ao vivo com pouca latência | Commit por medida; lotes de 10 s (gráfico atrasado) |
| `AUTOINCREMENT` | Ids nunca reaproveitados, essencial para o cursor do ao vivo | `rowid` padrão |
| Só **Parar** finaliza | Retomada automática exigida pelo professor | Marcar como "interrompido" e exigir ação manual |
| Um experimento ativo por vez | Há um instrumento; o banco protege contra bugs | Validação só no serviço |
| Resumo calculado na hora | Agregados em ~10⁵ linhas levam milissegundos | Tabela de resumo (mais código e risco de ficar defasada) |
| `LIKE` na busca | Suficiente nesse volume | FTS5 (complexidade sem necessidade) |
| Sem `CHECK` em `fonte` e `tipo` | A whitelist vive num só lugar (o serviço) | Duplicar a lista no esquema |

---

## 12. Tamanho, manutenção e migrações

**Tamanho (estimativa a validar com dados reais):** ~80 bytes por linha de `medidas`, contando os dois índices. A 5 medidas/s, uma série gera ~430 mil linhas por dia, ou **30–40 MB por dia**. Com 6,5 GB livres no cartão, isso é da ordem de meses de uma série contínua. Várias séries multiplicam esse valor. O serviço avisa em 80% de uso do disco (`DISCO_80`). Para medir o tamanho real depois, use `sqlite3_analyzer` ou a tabela virtual `dbstat`.

**Backup com o serviço rodando:** `sqlite3 labensol.db ".backup copia.db"` (ou `VACUUM INTO 'copia.db'`). Não copie o `.db` com `cp` enquanto o serviço grava: o conteúdo recente pode estar só no `-wal`.

**Migrações:**
- A versão do esquema fica em `PRAGMA user_version`.
- O serviço guarda os scripts em ordem (`0001_inicial.sql`, `0002_...sql`) e, ao subir, aplica os que faltam.
- Antes de migrar, faz uma cópia de segurança do banco.
- Se o banco tiver versão **maior** que a do código, o serviço se recusa a subir (evita corromper dados com um programa antigo).

---

## 13. Pontos em aberto

| # | Tema | Situação |
|---|---|---|
| 1 | Comandos SCPI e campos exatos do retrato do osciloscópio (TDS2000C) | Confirmar no manual de programação |
| 2 | Lista de tipos de medida aceitos (whitelist) | Confirmar no manual; hoje só `PK2PK` está em uso |
| 3 | Valor sentinela de medição inválida (`9.9E37`) | Recomendação: não gravar e registrar evento; confirmar no instrumento |
| 4 | Fuso horário do CSV (UTC ou local da Pi) | Os CSVs atuais usam hora local; definir |
| 5 | Limite crítico de disco (~95%), parando a gravação antes de encher | Proposto, aguarda aceite |
| 6 | Verificação periódica da configuração do osciloscópio durante um segmento (a cada 30–60 s) | Fora do escopo agora; o esquema já comporta (cada mudança abriria um segmento) |
| 7 | Ajuste do NTP dentro de um boot afetando `ts_utc_ms` | Limitação conhecida; `t_exp_s` não é afetado |