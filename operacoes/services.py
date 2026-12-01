import sqlite3

from django.db import OperationalError, transaction

from .models import Conta, Movimentacao


class SaldoInsuficiente(Exception):
    def __init__(self, saldo_centavos):
        self.saldo_centavos = saldo_centavos
        super().__init__("Saldo insuficiente.")


class ChaveConflitante(Exception):
    """A chave já pertence a outro lançamento."""


class BancoOcupado(Exception):
    """A escrita excedeu o tempo de espera pelo banco."""


def registrar_movimentacao(*, conta_id, tipo, valor_centavos, operador, chave):
    """Grava o lançamento e o saldo juntos ou recupera um envio confirmado."""
    if tipo not in Movimentacao.Tipo.values:
        raise ValueError("Tipo de movimentação inválido.")
    if type(valor_centavos) is not int or valor_centavos <= 0:
        raise ValueError("O valor em centavos deve ser um inteiro positivo.")

    try:
        # O modo IMMEDIATE reserva a escrita antes da primeira consulta.
        with transaction.atomic():
            existente = Movimentacao.objects.filter(chave=chave).first()
            if existente is not None:
                dados_anteriores = (
                    existente.conta_id,
                    existente.tipo,
                    existente.valor_centavos,
                    existente.operador_id,
                )
                dados_solicitados = (conta_id, tipo, valor_centavos, operador.pk)
                if dados_anteriores != dados_solicitados:
                    raise ChaveConflitante("A chave já foi usada em outro lançamento.")
                return existente

            conta = Conta.objects.get(pk=conta_id)
            variacao = valor_centavos if tipo == Movimentacao.Tipo.CREDITO else -valor_centavos
            novo_saldo = conta.saldo_centavos + variacao
            if novo_saldo < 0:
                raise SaldoInsuficiente(conta.saldo_centavos)

            movimentacao = Movimentacao.objects.create(
                conta=conta,
                tipo=tipo,
                valor_centavos=valor_centavos,
                operador=operador,
                chave=chave,
            )
            conta.saldo_centavos = novo_saldo
            conta.save(update_fields=("saldo_centavos",))
            return movimentacao
    except OperationalError as erro:
        codigo = getattr(erro.__cause__, "sqlite_errorcode", None)
        # Os oito bits inferiores também identificam a família dos erros estendidos.
        if codigo is not None and (codigo & 0xFF) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise BancoOcupado("O banco está ocupado. Tente novamente.") from erro
        raise
