import sys
from datetime import datetime
from getpass import getpass
from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from operacoes.models import Cliente, Conta, Movimentacao
from operacoes.services import registrar_movimentacao


USUARIO_DEMO = "operador"
GRUPO_OPERADORES = "Operadores"


class Command(BaseCommand):
    help = "Cria o usuário de demonstração e carrega movimentações fictícias."

    def add_arguments(self, parser):
        parser.add_argument("--senha", help="Senha para a criação inicial do operador fictício.")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Os dados fictícios só estão disponíveis no ambiente de demonstração.")

        operador = get_user_model().objects.filter(username=USUARIO_DEMO).first()
        if operador is None:
            operador = get_user_model()(username=USUARIO_DEMO)
            self.definir_senha(operador, options["senha"])
        elif not operador.groups.filter(name=GRUPO_OPERADORES).exists():
            raise CommandError("Já existe um usuário 'operador' fora do grupo Operadores.")

        with transaction.atomic():
            if operador.pk is None:
                operador.save()
                grupo, _ = Group.objects.get_or_create(name=GRUPO_OPERADORES)
                operador.groups.add(grupo)

            marina, _ = Cliente.objects.get_or_create(nome="Marina Costa")
            rafael, _ = Cliente.objects.get_or_create(nome="Rafael Alves")
            corrente_marina = self.conta(marina, "0231-5", Conta.Tipo.CORRENTE)
            poupanca_marina = self.conta(marina, "0246-3", Conta.Tipo.POUPANCA)
            corrente_rafael = self.conta(rafael, "0320-8", Conta.Tipo.CORRENTE)

            credito = Movimentacao.Tipo.CREDITO
            debito = Movimentacao.Tipo.DEBITO
            dia = datetime(2026, 11, 14, tzinfo=timezone.get_default_timezone())
            lancamentos = [
                ("marina-corrente-credito", corrente_marina, credito, 10_000, 9, 0),
                ("marina-poupanca-credito", poupanca_marina, credito, 5_000, 9, 10),
                ("marina-corrente-debito", corrente_marina, debito, 3_000, 10, 0),
                ("rafael-corrente-credito", corrente_rafael, credito, 22_500, 8, 45),
            ]
            for identificador, conta, tipo, valor, hora, minuto in lancamentos:
                horario = dia.replace(hour=hora, minute=minuto)
                self.lancamento(identificador, conta, tipo, valor, horario, operador)

        self.stdout.write(self.style.SUCCESS("Dados de demonstração disponíveis. Usuário operador."))

    def definir_senha(self, operador, senha):
        if senha is None:
            if not sys.stdin.isatty():
                raise CommandError("Execute em um terminal interativo ou informe --senha.")
            senha = getpass("Crie uma senha local para o usuário operador: ")
            if senha != getpass("Repita a senha: "):
                raise CommandError("As senhas precisam ser iguais.")
        try:
            validate_password(senha, operador)
        except ValidationError as erro:
            raise CommandError(" ".join(erro.messages)) from erro
        operador.set_password(senha)

    def conta(self, cliente, numero, tipo):
        conta, _ = Conta.objects.get_or_create(
            numero=numero,
            defaults={"cliente": cliente, "tipo": tipo},
        )
        if conta.cliente_id != cliente.pk or conta.tipo != tipo:
            raise CommandError(f"O número {numero} já pertence a outra conta.")
        return conta

    def lancamento(self, identificador, conta, tipo, valor, horario, operador):
        chave = uuid5(NAMESPACE_URL, f"bancoxp/demonstracao/{identificador}")
        if Movimentacao.objects.filter(chave=chave).exists():
            return
        movimentacao = registrar_movimentacao(
            conta_id=conta.pk,
            tipo=tipo,
            valor_centavos=valor,
            operador=operador,
            chave=chave,
        )
        # O horário fixo torna reproduzível a consulta histórica da demonstração.
        Movimentacao.objects.filter(pk=movimentacao.pk).update(registrado_em=horario)
