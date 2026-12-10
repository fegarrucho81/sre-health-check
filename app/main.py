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

from app.config import Settings

logger = logging.getLogger("app")


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    _configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Inicialização: aqui entrariam conexões com banco, cache, etc.
        logger.info("Iniciando %s v%s", settings.service_name, settings.version)
        yield
        # Encerramento: chamado quando o processo recebe SIGTERM.
        logger.info("Encerrando %s", settings.service_name)

    app = FastAPI(
        title="SRE Health Check",
        version=settings.version,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.started_at = time.monotonic()
    return app


# Instância usada pelo uvicorn: `uvicorn app.main:app`
app = create_app()
