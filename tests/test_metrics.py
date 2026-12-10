"""Testes das métricas Prometheus.

Usamos `registry.get_sample_value(...)` para ler o valor exato de uma série,
em vez de procurar texto no /metrics. É mais preciso e menos frágil.
"""

from prometheus_client.parser import text_string_to_metric_families


def requests_total(registry, method, route, status_code):
    value = registry.get_sample_value(
        "http_requests_total",
        {"method": method, "route": route, "status_code": status_code},
    )
    return value or 0.0


def test_metrics_endpoint_uses_prometheus_format(client):
    response = client.get("/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    # Se o parser oficial consegue ler, o Prometheus também consegue.
    # O parser devolve o nome da "família": Counters perdem o sufixo _total.
    names = {family.name for family in text_string_to_metric_families(response.text)}
    assert {
        "http_requests",
        "http_request_duration_seconds",
        "http_requests_in_progress",
        "app_info",
    } <= names


def test_request_counter_increments_by_one(client, registry):
    client.get("/health")
    client.get("/health")

    assert requests_total(registry, "GET", "/health", "200") == 2


def test_latency_histogram_observes_each_request(client, registry):
    client.get("/health")

    labels = {"method": "GET", "route": "/health"}
    assert registry.get_sample_value("http_request_duration_seconds_count", labels) == 1
    assert registry.get_sample_value("http_request_duration_seconds_sum", labels) > 0


def test_status_codes_are_counted_separately(make_client, registry):
    client = make_client(simulate_not_ready=True)

    client.get("/ready")  # 503
    client.get("/health")  # 200

    assert requests_total(registry, "GET", "/ready", "503") == 1
    assert requests_total(registry, "GET", "/health", "200") == 1


def test_unknown_paths_use_unmatched_label(client, registry):
    """Proteção contra explosão de cardinalidade: URLs aleatórias viram uma série só."""
    for i in range(5):
        client.get(f"/random-path-{i}")

    assert requests_total(registry, "GET", "unmatched", "404") == 5
    assert (
        registry.get_sample_value(
            "http_requests_total",
            {"method": "GET", "route": "/random-path-0", "status_code": "404"},
        )
        is None
    )


def test_route_label_uses_template_not_raw_path(sim_client, registry):
    sim_client.get("/simulate/latency?ms=0")

    assert requests_total(registry, "GET", "/simulate/latency", "200") == 1


def test_unknown_http_methods_are_grouped(client, registry):
    client.request("PROPFIND", "/health")

    assert requests_total(registry, "OTHER", "/health", "405") == 1


def test_in_progress_gauge_returns_to_zero(client, registry):
    client.get("/health")

    assert registry.get_sample_value("http_requests_in_progress") == 0


def test_app_info_exposes_version(client, registry):
    value = registry.get_sample_value(
        "app_info", {"service": "sre-health-check", "version": "0.1.0"}
    )
    assert value == 1


def test_latency_is_measured(sim_client, registry):
    sim_client.get("/simulate/latency?ms=100")

    labels = {"method": "GET", "route": "/simulate/latency"}
    total = registry.get_sample_value("http_request_duration_seconds_sum", labels)
    assert total >= 0.1
    # Uma requisição de 100 ms NÃO cabe no bucket de 50 ms, mas cabe no de 250 ms.
    bucket = "http_request_duration_seconds_bucket"
    assert registry.get_sample_value(bucket, {**labels, "le": "0.05"}) == 0
    assert registry.get_sample_value(bucket, {**labels, "le": "0.25"}) == 1
