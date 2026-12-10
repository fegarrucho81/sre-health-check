"""Endpoints de simulação de falhas (chaos engineering didático).

Só são registrados quando ENABLE_SIMULATION_ENDPOINTS=true. Quando desligados,
as rotas nem existem (respondem 404), então não ampliam a superfície de ataque.
Servem para ver erros e latência aparecendo nas métricas e treinar alertas.
"""

import asyncio

from fastapi import APIRouter, Query

router = APIRouter(prefix="/simulate", tags=["simulation"])


class SimulatedFailure(RuntimeError):
    """Exceção usada para simular um bug inesperado no código."""


@router.get("/error")
async def simulate_error() -> None:
    """Lança uma exceção não tratada: o cliente recebe 500 e a métrica registra."""
    raise SimulatedFailure("Falha simulada para testes de observabilidade")


@router.get("/latency")
async def simulate_latency(
    ms: int = Query(default=500, ge=0, le=10_000, description="Atraso em milissegundos"),
) -> dict:
    """Responde com atraso, para observar o histograma de latência.

    Usamos asyncio.sleep (e não time.sleep) para não bloquear o event loop:
    um time.sleep travaria TODAS as requisições concorrentes do processo.
    """
    await asyncio.sleep(ms / 1000)
    return {"slept_ms": ms}
