import logging

from django.contrib.sessions.middleware import SessionMiddleware
from django.db import OperationalError
from django.http import HttpResponse
from django.template.loader import render_to_string


logger = logging.getLogger(__name__)


def resposta_banco_indisponivel(erro):
    codigo = getattr(erro.__cause__, "sqlite_errorcode", None)
    logger.warning("Falha de acesso ao SQLite (código %s)", codigo)
    return HttpResponse(render_to_string("operacoes/indisponivel.html"), status=503)


class SessaoMiddleware(SessionMiddleware):
    def process_response(self, request, response):
        try:
            return super().process_response(request, response)
        except OperationalError as erro:
            return resposta_banco_indisponivel(erro)

    def process_exception(self, request, exception):
        if isinstance(exception, OperationalError):
            return resposta_banco_indisponivel(exception)
        return None
