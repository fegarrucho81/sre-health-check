"""Estado de prontidão (readiness) da aplicação.

Liveness e readiness respondem a perguntas diferentes:

- Liveness (/health): "o processo está vivo?" Se falhar, o orquestrador
  REINICIA o container. Por isso não deve depender de serviços externos.
- Readiness (/ready): "posso receber tráfego agora?" Se falhar, a instância
  só SAI DO BALANCEADOR, sem reiniciar. É aqui que checamos dependências.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

# Uma checagem é qualquer função sem argumentos que retorna True (ok) ou False.
ReadinessCheck = Callable[[], bool]


@dataclass
class ReadinessState:
    startup_complete: bool = False
    shutting_down: bool = False
    checks: dict[str, ReadinessCheck] = field(default_factory=dict)

    def register_check(self, name: str, check: ReadinessCheck) -> None:
        """Registra uma checagem extra (ex.: ping no banco de dados)."""
        self.checks[name] = check

    def evaluate(self) -> dict[str, bool]:
        """Executa todas as checagens e devolve o resultado de cada uma."""
        results = {
            "startup_complete": self.startup_complete,
            "not_shutting_down": not self.shutting_down,
        }
        for name, check in self.checks.items():
            try:
                results[name] = bool(check())
            except Exception:
                # Uma checagem que quebra conta como falha, nunca derruba o endpoint.
                results[name] = False
        return results
