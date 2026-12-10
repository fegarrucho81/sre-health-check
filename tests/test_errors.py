"""Testes do tratamento de erros, do request ID e dos endpoints de simulação."""

import logging

from app.config import Settings


def assert_error_format(response, status_code, code):
    assert response.status_code == status_code
    error = response.json()["error"]
    assert error["code"] == code
    assert error["message"]
    # O request_id do corpo deve ser o mesmo do cabeçalho, para correlação.
    assert error["request_id"] == response.headers["x-request-id"]
    return error


def test_not_found_returns_standard_error(client):
    assert_error_format(client.get("/does-not-exist"), 404, "not_found")


def test_method_not_allowed_returns_standard_error(client):
    assert_error_format(client.post("/health"), 405, "method_not_allowed")


def test_unhandled_exception_returns_safe_500(sim_client, registry, caplog):
    with caplog.at_level(logging.ERROR, logger="app.errors"):
        response = sim_client.get("/simulate/error")

    error = assert_error_format(response, 500, "internal_error")
    # Nada de detalhes internos para o cliente...
    assert "Traceback" not in response.text
    assert "SimulatedFailure" not in response.text
    # ...mas o log tem o traceback completo e o mesmo request_id.
    assert "SimulatedFailure" in caplog.text
    assert error["request_id"] in caplog.text
    # E o erro aparece nas métricas.
    assert (
        registry.get_sample_value(
            "http_requests_total",
            {"method": "GET", "route": "/simulate/error", "status_code": "500"},
        )
        == 1
    )


def test_validation_error_returns_details(sim_client):
    error = assert_error_format(sim_client.get("/simulate/latency?ms=-1"), 422, "validation_error")
    assert error["details"][0]["loc"] == ["query", "ms"]


def test_simulation_endpoints_disabled_by_default(client):
    assert client.get("/simulate/error").status_code == 404
    assert client.get("/simulate/latency").status_code == 404


def test_request_id_is_generated(client):
    request_id = client.get("/health").headers["x-request-id"]

    assert len(request_id) == 32  # uuid4 em hexadecimal


def test_valid_incoming_request_id_is_preserved(client):
    response = client.get("/health", headers={"X-Request-ID": "trace-abc.123"})

    assert response.headers["x-request-id"] == "trace-abc.123"


def test_unsafe_incoming_request_id_is_replaced(client):
    """IDs com caracteres estranhos são trocados, evitando injeção nos logs."""
    response = client.get("/health", headers={"X-Request-ID": "bad id\twith spaces"})

    assert response.headers["x-request-id"] != "bad id\twith spaces"
    assert len(response.headers["x-request-id"]) == 32


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("SERVICE_NAME", "meu-servico")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("SIMULATE_NOT_READY", "true")
    monkeypatch.setenv("ENABLE_SIMULATION_ENDPOINTS", "0")

    settings = Settings.from_env()

    assert settings.service_name == "meu-servico"
    assert settings.log_level == "DEBUG"
    assert settings.simulate_not_ready is True
    assert settings.enable_simulation_endpoints is False
