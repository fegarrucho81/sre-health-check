"""Middleware que coleta métricas de todas as requisições HTTP.

É um middleware ASGI "puro" (e não um BaseHTTPMiddleware) porque:
- tem menos overhead, o que importa num código que roda em toda requisição;
- enxerga a exceção quando uma rota quebra, então conseguimos contar o 500
  mesmo quando a resposta de erro é gerada por um handler mais externo.
"""

import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.metrics import Metrics

# Métodos fora desta lista viram "OTHER", para limitar a cardinalidade.
KNOWN_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}

UNMATCHED_ROUTE = "unmatched"


def _route_label(scope: Scope) -> str:
    """Devolve o template da rota (ex.: /items/{id}), nunca o caminho bruto.

    Usar o caminho bruto (/items/123, /items/124, ...) criaria uma série
    temporal nova por URL. Isso é a "explosão de cardinalidade", que pode
    derrubar o Prometheus. Caminhos que não casam com nenhuma rota viram
    "unmatched".
    """
    route = scope.get("route")
    path = getattr(route, "path", None)
    return path or UNMATCHED_ROUTE


class MetricsMiddleware:
    def __init__(self, app: ASGIApp, metrics: Metrics) -> None:
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Só medimos HTTP; eventos de lifespan e websockets passam direto.
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope["method"] if scope["method"] in KNOWN_METHODS else "OTHER"
        status_code = 500  # Se nada for enviado, consideramos erro do servidor.

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        self.metrics.requests_in_progress.inc()
        start = time.perf_counter()  # Relógio monotônico, imune a ajustes de hora.
        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            # Exceção não tratada: o cliente vai receber 500.
            status_code = 500
            raise
        finally:
            duration = time.perf_counter() - start
            route = _route_label(scope)
            self.metrics.requests_in_progress.dec()
            self.metrics.request_duration.labels(method, route).observe(duration)
            self.metrics.requests_total.labels(method, route, str(status_code)).inc()
