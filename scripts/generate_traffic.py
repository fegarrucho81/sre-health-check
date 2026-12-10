"""Gera tráfego sintético contra a aplicação para ver as métricas em ação.

Só usa a biblioteca padrão do Python, então roda sem instalar nada.

Exemplos:
    python scripts/generate_traffic.py                       # tráfego saudável
    python scripts/generate_traffic.py --error-rate 0.2      # 20% de erros 5xx
    python scripts/generate_traffic.py --slow-rate 0.3 --slow-ms 800
    python scripts/generate_traffic.py --duration 300 --rps 20

Erros e lentidão usam os endpoints /simulate/*, que precisam estar habilitados
(ENABLE_SIMULATION_ENDPOINTS=true, como no compose.yaml).
"""

import argparse
import random
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor


def request(url: str) -> int:
    try:
        with urllib.request.urlopen(url, timeout=15) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except (urllib.error.URLError, TimeoutError):
        return 0  # Falha de conexão: o serviço nem respondeu.


def pick_path(args: argparse.Namespace) -> str:
    roll = random.random()
    if roll < args.error_rate:
        return "/simulate/error"
    if roll < args.error_rate + args.slow_rate:
        return f"/simulate/latency?ms={args.slow_ms}"
    if roll < args.error_rate + args.slow_rate + 0.05:
        return f"/rota-inexistente-{random.randint(1, 1000)}"  # Gera 404s.
    # Tráfego "normal": latência pequena e variada, para o histograma ter forma.
    return random.choice(["/health", "/ready", f"/simulate/latency?ms={random.randint(5, 120)}"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--duration", type=int, default=120, help="segundos")
    parser.add_argument("--rps", type=float, default=10, help="requisições por segundo")
    parser.add_argument("--error-rate", type=float, default=0.0)
    parser.add_argument("--slow-rate", type=float, default=0.0)
    parser.add_argument("--slow-ms", type=int, default=800)
    args = parser.parse_args()

    statuses: Counter[int] = Counter()
    interval = 1 / args.rps
    deadline = time.monotonic() + args.duration
    print(f"Gerando ~{args.rps} req/s contra {args.url} por {args.duration}s (Ctrl+C para parar)")

    # Threads: uma requisição lenta não pode atrasar as próximas.
    with ThreadPoolExecutor(max_workers=50) as pool:
        futures = []
        try:
            while time.monotonic() < deadline:
                futures.append(pool.submit(request, args.url + pick_path(args)))
                time.sleep(interval)
        except KeyboardInterrupt:
            print("\nInterrompido.")
        for future in futures:
            statuses[future.result()] += 1

    print("Respostas por status:", dict(sorted(statuses.items())))


if __name__ == "__main__":
    main()
