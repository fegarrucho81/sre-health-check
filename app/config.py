"""Configuração da aplicação lida de variáveis de ambiente.

Seguimos o fator III do "Twelve-Factor App": a configuração fica no ambiente,
não no código. A mesma imagem Docker roda em dev, staging e produção; só as
variáveis mudam.
"""

import os
from dataclasses import dataclass

from app import __version__

_TRUE_VALUES = {"1", "true", "yes", "on"}


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in _TRUE_VALUES


@dataclass(frozen=True)
class Settings:
    """Configurações imutáveis (frozen) para evitar alterações acidentais em runtime."""

    service_name: str = "sre-health-check"
    version: str = __version__
    log_level: str = "INFO"
    # Força o /ready a responder 503, para treinar o comportamento do balanceador.
    simulate_not_ready: bool = False
    # Habilita os endpoints /simulate/*. Desligado por padrão: nunca em produção.
    enable_simulation_endpoints: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            service_name=os.getenv("SERVICE_NAME", cls.service_name),
            log_level=os.getenv("LOG_LEVEL", cls.log_level).upper(),
            simulate_not_ready=_env_bool("SIMULATE_NOT_READY"),
            enable_simulation_endpoints=_env_bool("ENABLE_SIMULATION_ENDPOINTS"),
        )
