"""Ponto de entrada da aplicação (padrão app factory).

`create_app()` monta uma instância nova da aplicação a cada chamada. Isso
permite que cada teste tenha uma app isolada e que a configuração seja
injetada de fora, em vez de ficar fixa em variáveis globais.
"""

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_client import CollectorRegistry

from app.config import Settings
from app.errors import RequestIDMiddleware, register_error_handlers
from app.metrics import Metrics
from app.middleware import MetricsMiddleware
from app.routes import health
from app.routes import metrics as metrics_routes
from app.routes import simulate
from app.state import ReadinessState

logger = logging.getLogger("app")


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


def create_app(
    settings: Settings | None = None,
    registry: CollectorRegistry | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    _configure_logging(settings.log_level)

    metrics = Metrics(registry)
    metrics.app_info.info({"service": settings.service_name, "version": settings.version})

    readiness = ReadinessState()
    if settings.simulate_not_ready:
        # Dependência fictícia sempre indisponível, para fins didáticos.
        readiness.register_check("simulated_dependency", lambda: False)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Inicialização: aqui entrariam conexões com banco, cache, etc.
        logger.info("Iniciando %s v%s", settings.service_name, settings.version)
        readiness.startup_complete = True
        logger.info("Aplicação pronta para receber tráfego")
        yield
        # Encerramento: chamado quando o processo recebe SIGTERM. Marcamos
        # "not ready" primeiro para o balanceador parar de enviar tráfego.
        readiness.shutting_down = True
        logger.info("Encerrando %s", settings.service_name)

    app = FastAPI(
        title="SRE Health Check",
        version=settings.version,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.started_at = time.monotonic()
    app.state.readiness = readiness
    app.state.metrics = metrics

    # Ordem dos middlewares: o último adicionado é o mais externo. O request ID
    # fica por fora para existir durante todo o processamento, inclusive nos erros.
    app.add_middleware(MetricsMiddleware, metrics=metrics)
    app.add_middleware(RequestIDMiddleware)
    register_error_handlers(app)

    app.include_router(health.router)
    app.include_router(metrics_routes.router)
    if settings.enable_simulation_endpoints:
        logger.warning("Endpoints /simulate/* HABILITADOS: não use em produção")
        app.include_router(simulate.router)
    return app


# Instância usada pelo uvicorn: `uvicorn app.main:app`
app = create_app()
