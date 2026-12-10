"""Fixtures compartilhadas pelos testes.

Cada teste recebe uma app nova com um CollectorRegistry próprio. Assim os
contadores começam em zero em todo teste e um teste nunca interfere no outro.
"""

from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from prometheus_client import CollectorRegistry

from app.config import Settings
from app.main import create_app


@pytest.fixture
def registry() -> CollectorRegistry:
    return CollectorRegistry()


@pytest.fixture
def make_client(registry: CollectorRegistry) -> Iterator[Callable[..., TestClient]]:
    """Fábrica de clients: permite criar a app com configurações diferentes."""
    clients: list[TestClient] = []

    def _make(**settings_overrides) -> TestClient:
        settings = Settings(**settings_overrides)
        # raise_server_exceptions=False: queremos ver a resposta 500 que o
        # cliente real veria, e não a exceção propagada para dentro do teste.
        client = TestClient(
            create_app(settings, registry=registry), raise_server_exceptions=False
        )
        client.__enter__()  # Dispara o lifespan (startup).
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.__exit__(None, None, None)  # Dispara o shutdown.


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()


@pytest.fixture
def sim_client(make_client) -> TestClient:
    """Client com os endpoints /simulate/* habilitados."""
    return make_client(enable_simulation_endpoints=True)
