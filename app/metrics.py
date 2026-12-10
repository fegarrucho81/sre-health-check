"""Definição das métricas Prometheus (método RED: Rate, Errors, Duration).

Cada instância da app recebe seu próprio `CollectorRegistry`. O registro
global padrão do prometheus-client causaria erros de "métrica duplicada" e
vazamento de estado entre testes, já que cada teste cria uma app nova.
"""

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    Info,
)
from prometheus_client import gc_collector, platform_collector, process_collector

# Buckets do histograma de latência, em segundos. Cobrem de 5 ms a 10 s.
# Os limites precisam conter o seu SLO: se o objetivo é "p99 < 300 ms",
# deve existir um bucket perto de 0.3 para o cálculo ser preciso.
LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.3, 0.5, 1.0, 2.5, 5.0, 10.0)


class Metrics:
    def __init__(self, registry: CollectorRegistry | None = None) -> None:
        self.registry = registry or CollectorRegistry()

        # Counter: só cresce. A taxa (rate) vem da consulta no Prometheus:
        #   sum(rate(http_requests_total[5m])) by (route)
        # O label status_code permite calcular a taxa de erros (5xx / total).
        self.requests_total = Counter(
            "http_requests_total",
            "Total de requisições HTTP recebidas.",
            ["method", "route", "status_code"],
            registry=self.registry,
        )

        # Histogram: distribuição da latência. Permite calcular percentis
        # agregando várias réplicas, o que um Summary não permite:
        #   histogram_quantile(0.99, sum(rate(http_request_duration_seconds_bucket[5m])) by (le))
        self.request_duration = Histogram(
            "http_request_duration_seconds",
            "Latência das requisições HTTP, em segundos.",
            ["method", "route"],
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )

        # Gauge: sobe e desce. Requisições simultâneas indicam saturação.
        self.requests_in_progress = Gauge(
            "http_requests_in_progress",
            "Requisições HTTP sendo processadas neste momento.",
            registry=self.registry,
        )

        # Info: metadados fixos. Útil para correlacionar erros com um deploy.
        self.app_info = Info(
            "app",
            "Informações sobre a aplicação.",
            registry=self.registry,
        )

        # Métricas de processo e runtime (CPU, memória, GC, versão do Python).
        process_collector.ProcessCollector(registry=self.registry)
        platform_collector.PlatformCollector(registry=self.registry)
        gc_collector.GCCollector(registry=self.registry)
