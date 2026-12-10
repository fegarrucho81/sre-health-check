"""Tratamento centralizado de erros e correlação por request ID.

Princípios:
- Todo erro responde no mesmo formato JSON, então clientes e dashboards não
  precisam tratar formatos diferentes.
- Erros inesperados (500) nunca expõem stack trace ao cliente, porque isso
  vaza detalhes internos. O traceback completo vai só para o log.
- Toda resposta carrega o cabeçalho X-Request-ID, que também aparece no log.
  Com ele, um erro reportado por um usuário leva direto à linha de log certa.
"""

import logging
import re
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger("app.errors")

REQUEST_ID_HEADER = "X-Request-ID"
# Aceitamos o ID enviado pelo cliente (ou por um proxy) só se for "seguro":
# isso evita injeção de conteúdo arbitrário nos logs.
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_ERROR_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    422: "validation_error",
    503: "service_unavailable",
}


class RequestIDMiddleware:
    """Garante um request ID em toda requisição e o devolve na resposta."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if _VALID_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
            await send(message)

        await self.app(scope, receive, send_wrapper)


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = get_request_id(request)
    body: dict[str, Any] = {
        "error": {"code": code, "message": message, "request_id": request_id}
    }
    if details is not None:
        body["error"]["details"] = details
    # O cabeçalho é adicionado aqui também porque o handler de 500 roda fora
    # do RequestIDMiddleware e a resposta dele não passa pelo send_wrapper.
    return JSONResponse(
        status_code=status_code,
        content=body,
        headers={**(headers or {}), REQUEST_ID_HEADER: request_id},
    )


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    """404, 405 e qualquer HTTPException lançada pelas rotas."""
    code = _ERROR_CODES.get(exc.status_code, "http_error")
    return error_response(
        request, exc.status_code, code, str(exc.detail), headers=exc.headers
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """422: parâmetros inválidos. Devolvemos os detalhes para o cliente corrigir."""
    return error_response(
        request,
        422,
        "validation_error",
        "Parâmetros da requisição inválidos.",
        details=jsonable_encoder(exc.errors()),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """500: erro inesperado. Log completo para nós, mensagem genérica para o cliente."""
    request_id = get_request_id(request)
    logger.exception(
        "Erro não tratado em %s %s (request_id=%s)",
        request.method,
        request.url.path,
        request_id,
    )
    return error_response(request, 500, "internal_error", "Erro interno do servidor.")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
