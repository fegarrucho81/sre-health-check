"""Endpoints de saúde: /health (liveness) e /ready (readiness)."""

import time
from datetime import UTC, datetime

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(request: Request) -> dict:
    """Liveness: propositalmente leve, sem checar dependências externas."""
    settings = request.app.state.settings
    uptime = time.monotonic() - request.app.state.started_at
    return {
        "status": "ok",
        "service": settings.service_name,
        "version": settings.version,
        "uptime_seconds": round(uptime, 3),
        "timestamp": datetime.now(UTC).isoformat(),
    }


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    """Readiness: 200 se todas as checagens passam, 503 caso contrário.

    O 503 (Service Unavailable) é o código que balanceadores e o Kubernetes
    entendem como "não mande tráfego para mim agora".
    """
    checks = request.app.state.readiness.evaluate()
    is_ready = all(checks.values())
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={"status": "ready" if is_ready else "not_ready", "checks": checks},
    )
