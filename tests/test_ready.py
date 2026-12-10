"""Testes do endpoint de readiness (/ready) e do estado de prontidão."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.state import ReadinessState


def test_ready_after_startup(client):
    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"startup_complete": True, "not_shutting_down": True},
    }


def test_not_ready_when_dependency_fails(make_client):
    client = make_client(simulate_not_ready=True)

    response = client.get("/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["simulated_dependency"] is False


def test_not_ready_after_shutdown(registry):
    """No shutdown a app deve se marcar "not ready" para drenar o tráfego."""
    app = create_app(Settings(), registry=registry)
    readiness = app.state.readiness

    with TestClient(app):  # Entrar dispara o startup; sair dispara o shutdown.
        assert all(readiness.evaluate().values())

    assert readiness.evaluate()["not_shutting_down"] is False


def test_not_ready_before_startup():
    state = ReadinessState()

    assert state.evaluate()["startup_complete"] is False


def test_check_that_raises_counts_as_failure():
    """Uma checagem com bug não pode derrubar o /ready: ela vira False."""
    state = ReadinessState(startup_complete=True)

    def broken_check() -> bool:
        raise ConnectionError("banco fora do ar")

    state.register_check("database", broken_check)

    assert state.evaluate()["database"] is False
