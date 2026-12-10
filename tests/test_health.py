"""Testes do endpoint de liveness (/health)."""

from datetime import datetime


def test_health_returns_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "sre-health-check"
    assert body["version"] == "0.1.0"


def test_health_reports_uptime_and_timestamp(client):
    body = client.get("/health").json()

    assert body["uptime_seconds"] >= 0
    # O timestamp deve ser ISO 8601 com fuso horário (UTC).
    assert datetime.fromisoformat(body["timestamp"]).tzinfo is not None


def test_health_stays_ok_when_not_ready(make_client):
    """Liveness não depende de dependências: mesmo "not ready", segue vivo.

    Se o /health falhasse aqui, o orquestrador reiniciaria o container à toa.
    """
    client = make_client(simulate_not_ready=True)

    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200
