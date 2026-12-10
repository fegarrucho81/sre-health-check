"""Endpoint /metrics no formato de exposição do Prometheus."""

from fastapi import APIRouter, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

router = APIRouter(tags=["observability"])


@router.get("/metrics")
async def metrics(request: Request) -> Response:
    """O Prometheus usa o modelo pull: ele busca este endpoint periodicamente.

    O Content-Type correto indica ao Prometheus a versão do formato de texto.
    """
    registry = request.app.state.metrics.registry
    return Response(content=generate_latest(registry), media_type=CONTENT_TYPE_LATEST)
