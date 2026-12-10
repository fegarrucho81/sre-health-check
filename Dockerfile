# Imagem slim: Debian mínimo com Python. Menor, baixa mais rápido e tem menos
# pacotes (e portanto menos vulnerabilidades) do que a imagem completa.
FROM python:3.13-slim

# PYTHONDONTWRITEBYTECODE: não gera arquivos .pyc dentro do container.
# PYTHONUNBUFFERED: logs saem na hora, sem buffer (essencial para `docker logs`).
# PIP_NO_CACHE_DIR: não guarda o cache do pip na imagem, que fica menor.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Usuário sem privilégios: se a aplicação for comprometida, o atacante não é root.
RUN groupadd --system app && useradd --system --gid app --no-create-home app

# Dependências ANTES do código: o Docker reaproveita esta camada do cache
# enquanto o requirements.txt não mudar, então alterar código não reinstala tudo.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

USER app

EXPOSE 8000

# O próprio Docker passa a saber se o container está saudável (`docker ps`).
# Usamos urllib do Python porque a imagem slim não tem curl.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

# Formato exec (lista JSON): o uvicorn vira o PID 1 e recebe o SIGTERM do
# `docker stop` diretamente, permitindo o desligamento gracioso. No formato
# shell (string), quem receberia o sinal seria o /bin/sh, não a aplicação.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "20"]
