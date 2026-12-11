# sre-health-check

Serviço HTTP de exemplo, construído para praticar **observabilidade e princípios de SRE**:
health checks de liveness e readiness, métricas no formato Prometheus, tratamento de
erros padronizado, testes automatizados e execução em container.

## Sumário

- [Arquitetura](#arquitetura)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Instalação](#instalação)
- [Execução](#execução)
- [Endpoints](#endpoints)
- [Métricas](#métricas)
- [Tratamento de erros](#tratamento-de-erros)
- [Testes](#testes)
- [Docker](#docker)
- [Observabilidade local (Prometheus + Grafana)](#observabilidade-local-prometheus--grafana)
- [CI/CD (GitHub Actions)](#cicd-github-actions)
- [Configuração](#configuração)

## Arquitetura

```
Requisição
   │
   ▼
RequestIDMiddleware   → garante um X-Request-ID para correlacionar resposta e log
   │
   ▼
MetricsMiddleware     → mede latência, conta requisições e registra o status
   │
   ▼
Rotas (/health, /ready, /metrics, /simulate/*)
   │
   ▼
Exception handlers    → convertem qualquer erro em JSON padronizado
```

Decisões principais:

- **App factory (`create_app()`)**: cada chamada cria uma aplicação nova. Os testes
  ganham isolamento total e a configuração entra de fora, por variáveis de ambiente.
- **Registro de métricas por instância**: cada app tem o seu `CollectorRegistry`,
  evitando estado global compartilhado entre testes.
- **Lifespan**: a aplicação só se declara pronta depois de inicializar e volta a
  "não pronta" ao receber o sinal de encerramento, permitindo um desligamento gracioso.
- **Middlewares ASGI puros**: menos overhead e visibilidade das exceções, então até
  erros 500 inesperados são contabilizados nas métricas.

## Estrutura do projeto

```
sre-health-check/
├── app/
│   ├── main.py            # create_app(), lifespan e registro de rotas/middlewares
│   ├── config.py          # configurações lidas de variáveis de ambiente
│   ├── state.py           # estado de prontidão e checagens do /ready
│   ├── metrics.py         # definição das métricas Prometheus
│   ├── middleware.py      # coleta de métricas por requisição
│   ├── errors.py          # handlers de erro e middleware de request ID
│   └── routes/
│       ├── health.py      # /health e /ready
│       ├── metrics.py     # /metrics
│       └── simulate.py    # /simulate/* (simulação de falhas, opcional)
├── tests/                 # suíte Pytest
├── monitoring/            # configuração do Prometheus e do Grafana
├── scripts/               # gerador de tráfego para testes de observabilidade
├── .github/workflows/     # pipeline de CI/CD
├── requirements.txt       # dependências de produção
├── requirements-dev.txt   # dependências de desenvolvimento e testes
├── pyproject.toml         # configuração do Ruff, do Pytest e da cobertura
├── compose.yaml           # app + Prometheus + Grafana
├── Dockerfile
└── .dockerignore
```

## Instalação

Requisitos: **Python 3.13+** (e Docker, para rodar em container).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

> Use `python -m pip` em vez de `pip`: assim os pacotes vão para o mesmo Python que
> executa o projeto, mesmo que existam várias instalações de Python na máquina.

## Execução

```powershell
uvicorn app.main:app --reload --port 8000
```

- API: http://localhost:8000
- Documentação interativa (Swagger): http://localhost:8000/docs

Para habilitar os endpoints de simulação de falhas:

```powershell
$env:ENABLE_SIMULATION_ENDPOINTS = "true"
uvicorn app.main:app --reload --port 8000
```

## Endpoints

| Método | Rota                 | Finalidade                                   | Respostas      |
|--------|----------------------|----------------------------------------------|----------------|
| GET    | `/health`            | Liveness: o processo está vivo?              | 200            |
| GET    | `/ready`             | Readiness: pode receber tráfego?             | 200 / 503      |
| GET    | `/metrics`           | Métricas no formato Prometheus               | 200            |
| GET    | `/simulate/error`    | Lança um erro inesperado (opcional)          | 500            |
| GET    | `/simulate/latency`  | Responde após `ms` milissegundos (opcional)  | 200 / 422      |

### `GET /health` (liveness)

```json
{
  "status": "ok",
  "service": "sre-health-check",
  "version": "0.1.0",
  "uptime_seconds": 42.517,
  "timestamp": "2026-12-10T21:56:18.081238+00:00"
}
```

É **propositalmente leve** e não verifica dependências externas. Num orquestrador como
o Kubernetes, falha de liveness **reinicia** o container. Se o `/health` dependesse do
banco de dados, uma queda do banco reiniciaria todas as réplicas sem motivo,
transformando uma falha parcial em indisponibilidade total.

### `GET /ready` (readiness)

```json
{ "status": "ready", "checks": { "startup_complete": true, "not_shutting_down": true } }
```

Responde **503** com `"status": "not_ready"` quando alguma checagem falha. Falha de
readiness apenas **tira a instância do balanceador**, sem reiniciá-la. É o lugar certo
para verificar dependências. Novas checagens são registradas com
`readiness.register_check("nome", funcao)`, e uma checagem que lança exceção conta como
falha, sem derrubar o endpoint.

### `GET /metrics`

Texto no formato de exposição do Prometheus. O Prometheus usa o modelo **pull**: ele
consulta este endpoint periodicamente (o *scrape*).

### `GET /simulate/*` (opcional)

Desligados por padrão (as rotas nem existem e respondem 404). Com
`ENABLE_SIMULATION_ENDPOINTS=true`, servem para ver erros e latência aparecendo nas
métricas e para treinar consultas e alertas. **Não habilite em produção.**

## Métricas

As métricas seguem o **método RED** (*Rate, Errors, Duration*), o padrão para serviços
orientados a requisições:

| Métrica                          | Tipo      | Labels                            | Para que serve |
|----------------------------------|-----------|-----------------------------------|----------------|
| `http_requests_total`            | Counter   | `method`, `route`, `status_code`  | Tráfego e taxa de erros |
| `http_request_duration_seconds`  | Histogram | `method`, `route`                 | Latência e percentis (p95, p99) |
| `http_requests_in_progress`      | Gauge     | (nenhum)                          | Saturação: requisições simultâneas |
| `app_info`                       | Info      | `service`, `version`              | Correlacionar mudanças com deploys |
| `process_*`, `python_*`          | vários    | (nenhum)                          | CPU, memória, GC, descritores de arquivo |

Exemplos de consultas PromQL:

```promql
# Requisições por segundo, por rota
sum by (route) (rate(http_requests_total[5m]))

# Taxa de erros 5xx (base de um SLO de disponibilidade)
sum(rate(http_requests_total{status_code=~"5.."}[5m]))
  / sum(rate(http_requests_total[5m]))

# Latência p99, agregando todas as réplicas
histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket[5m])))
```

**Por que Histogram e não Summary?** Histogramas podem ser somados entre réplicas antes
de calcular o percentil. Com Summary, cada instância calcula o próprio p99 e não existe
forma matematicamente correta de combiná-los.

**Cardinalidade.** O label `route` usa o *template* da rota (`/items/{id}`), nunca o
caminho bruto (`/items/123`). Caminhos inexistentes viram `route="unmatched"` e métodos
HTTP incomuns viram `method="OTHER"`. Sem isso, um robô varrendo URLs aleatórias criaria
milhares de séries temporais e poderia derrubar o Prometheus.

## Tratamento de erros

Todo erro responde no mesmo formato:

```json
{
  "error": {
    "code": "not_found",
    "message": "Not Found",
    "request_id": "692b9e4b7b5b4b19bc70913f438d2b3d"
  }
}
```

| Situação                         | Status | `code`               |
|----------------------------------|--------|----------------------|
| Rota inexistente                 | 404    | `not_found`          |
| Método não permitido             | 405    | `method_not_allowed` |
| Parâmetro inválido               | 422    | `validation_error` (inclui `details`) |
| Exceção inesperada               | 500    | `internal_error`     |

- Erros 500 **nunca expõem stack trace** ao cliente. O traceback completo vai para o log,
  junto com o `request_id`.
- Toda resposta tem o cabeçalho `X-Request-ID`. Se a requisição já trouxer um ID válido
  (por exemplo, vindo de um proxy), ele é reaproveitado. IDs com caracteres inseguros são
  substituídos, evitando injeção de conteúdo nos logs.

## Testes

```powershell
python -m pytest              # roda a suíte
python -m pytest --cov        # com relatório de cobertura (mínimo exigido: 90%)
```

O que é validado:

- `/health` retorna 200 e continua 200 mesmo quando a app não está pronta.
- `/ready` retorna 200 após o startup, 503 quando uma checagem falha e marca
  "not shutting down = false" no encerramento.
- `/metrics` é legível pelo parser oficial do Prometheus.
- Contadores aumentam exatamente 1 por requisição, com os labels corretos.
- Caminhos inexistentes usam `route="unmatched"` (proteção de cardinalidade).
- A latência cai no bucket correto do histograma.
- Erros 500 retornam JSON seguro, são logados com traceback e aparecem nas métricas.
- O `X-Request-ID` é gerado, propagado ou substituído conforme o caso.

Cada teste recebe uma aplicação nova com o próprio registro de métricas (veja
`tests/conftest.py`), então nenhum teste interfere no outro. Avisos de depreciação
são tratados como erro, para descobrirmos cedo o que vai quebrar em versões futuras.

## Docker

```powershell
docker build -t sre-health-check .
docker run --rm -p 8000:8000 --name sre-health-check sre-health-check
```

Com simulação de falhas habilitada:

```powershell
docker run --rm -p 8000:8000 -e ENABLE_SIMULATION_ENDPOINTS=true sre-health-check
```

Boas práticas aplicadas no `Dockerfile`:

- **`python:3.13-slim`**: imagem menor e com menos superfície de ataque.
- **Usuário não-root**: limita o estrago caso a aplicação seja comprometida.
- **Cache de camadas**: `requirements.txt` é copiado antes do código, então alterar o
  código não reinstala as dependências.
- **`HEALTHCHECK`** consultando `/health`: o `docker ps` mostra se o container está
  `healthy`.
- **`CMD` em formato exec**: o uvicorn é o PID 1 e recebe o `SIGTERM` do `docker stop`
  diretamente, com até 20 s para concluir as requisições em andamento.

## Observabilidade local (Prometheus + Grafana)

O `compose.yaml` sobe a aplicação junto com Prometheus e Grafana já configurados:

```powershell
docker compose up -d --build
```

| Serviço     | Endereço                     | Para que serve |
|-------------|------------------------------|----------------|
| Aplicação   | http://localhost:8000/docs   | API (com `/simulate/*` habilitado) |
| Prometheus  | http://localhost:9090        | Coleta as métricas a cada 5 s e avalia os alertas |
| Grafana     | http://localhost:3000        | Dashboard "SRE Health Check" (acesso anônimo; admin/admin para editar) |

Para ver os gráficos e os alertas reagirem, gere tráfego com erros e lentidão:

```powershell
python scripts/generate_traffic.py --duration 300 --error-rate 0.15 --slow-rate 0.15
```

Em cerca de 2 minutos os alertas `HighErrorRate` e `HighLatencyP99` passam de
*pending* para *firing* em http://localhost:9090/alerts. Para testar o `ServiceDown`,
pare a aplicação com `docker compose stop app`.

O que foi configurado em `monitoring/`:

- **`prometheus/prometheus.yml`**: coleta o `/metrics` da aplicação pelo nome do serviço
  (`app:8000`) dentro da rede do Compose.
- **`prometheus/alerts.yml`**: três alertas baseados em **sintomas** que o usuário
  sente: serviço fora do ar, taxa de erros 5xx acima de 5% e p99 acima de 500 ms. Cada
  um tem um `for:` para ignorar picos curtos.
- **`grafana/`**: datasource e dashboard **provisionados como código**. O dashboard
  segue os sinais de ouro (tráfego, erros, latência, saturação) e é versionado no Git.
  Alterações pela interface não são salvas, de propósito.

Para derrubar tudo: `docker compose down` (acrescente `-v` para apagar também os dados).

## CI/CD (GitHub Actions)

O workflow `.github/workflows/ci-cd.yml` roda em toda pull request e em todo push na `main`:

```
lint (ruff) ──┐
              ├──> build + smoke test do container ──> publicar imagem (só na main)
testes ───────┘
```

| Job | O que valida |
|-----|--------------|
| **Lint** | `ruff check` (erros e más práticas) e `ruff format --check` (formatação padronizada) |
| **Testes** | Suíte Pytest com cobertura mínima de 90%. O resumo aparece na página da execução |
| **Build + smoke test** | Constrói a imagem, espera o `HEALTHCHECK` ficar `healthy`, chama `/health`, `/ready` e `/metrics`, confirma que `/simulate/*` está desligado e que o container encerra com código 0 ao receber `SIGTERM` |
| **Publicar (CD)** | Só após o merge na `main`: envia a imagem para o GitHub Container Registry |

A imagem publicada recebe duas tags:

- `ghcr.io/fegarrucho81/sre-health-check:sha-<commit>`: imutável, permite rollback exato.
- `ghcr.io/fegarrucho81/sre-health-check:latest`: sempre a última versão da `main`.

### Testes de observabilidade (`.github/workflows/observability.yml`)

Um segundo workflow, também disparado em toda PR, testa o **monitoramento**:

- `promtool check config`: valida a sintaxe do `prometheus.yml` e do `alerts.yml`.
- `promtool test rules`: testes unitários dos alertas em
  `monitoring/prometheus/alerts_test.yml`. Simulam séries de métricas e verificam
  que cada alerta dispara quando deve e fica quieto quando não deve.
- Validação do JSON do dashboard e do `compose.yaml`.
- **Teste de integração**: sobe a stack inteira, gera tráfego com 30% de erros e
  confirma que o Prometheus coletou as métricas, que as regras carregaram, que o alerta
  `HighErrorRate` reagiu e que o Grafana subiu com o dashboard.

Para rodar os testes dos alertas localmente:

```powershell
docker run --rm --entrypoint promtool -v "${PWD}/monitoring/prometheus:/etc/prometheus:ro" -w /etc/prometheus prom/prometheus:v3.16.0 test rules alerts_test.yml
```

Para rodar o mesmo lint localmente antes de abrir uma PR:

```powershell
ruff check . ; ruff format --check .
```

## Configuração

| Variável                       | Padrão              | Descrição |
|--------------------------------|---------------------|-----------|
| `SERVICE_NAME`                 | `sre-health-check`  | Nome exibido no `/health` e no `app_info` |
| `LOG_LEVEL`                    | `INFO`              | Nível de log (`DEBUG`, `INFO`, `WARNING`...) |
| `SIMULATE_NOT_READY`           | `false`             | Força o `/ready` a responder 503 |
| `ENABLE_SIMULATION_ENDPOINTS`  | `false`             | Habilita as rotas `/simulate/*` |
