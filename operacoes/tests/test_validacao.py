from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.contrib.sessions.backends.db import SessionStore
from django.db import OperationalError
from django.test import Client, TestCase
from django.urls import reverse

from operacoes.models import Cliente, Conta, Movimentacao
from operacoes.services import registrar_movimentacao


class ValidacaoTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.operador = User.objects.create_user("operador", password="Senha de teste 248")
        cls.operador.groups.add(Group.objects.create(name="Operadores"))
        cls.cliente = Cliente.objects.create(nome="Marina Costa")

    def test_data_fora_do_intervalo_aceito_pelo_banco(self):
        conta = Conta.objects.create(cliente=self.cliente, numero="0231-5", tipo=Conta.Tipo.CORRENTE)
        registrar_movimentacao(
            conta_id=conta.pk, tipo=Movimentacao.Tipo.CREDITO, valor_centavos=1000,
            operador=self.operador, chave=uuid4(),
        )
        self.client.force_login(self.operador)
        for quando in ("0001-01-01T00:00:00+02:00", "0001-01-01T00:00:00+00:00"):
            with self.subTest(quando=quando):
                resposta = self.client.get(reverse("painel"), {"quando": quando})
                self.assertContains(resposta, "Informe uma data e hora válidas.")
                self.assertIsNone(resposta.context["saldo_historico"])

    def test_painel_orienta_cache_a_descartar_conteudo_financeiro(self):
        self.client.force_login(self.operador)
        resposta = self.client.get(reverse("painel"))
        self.assertContains(resposta, "Marina Costa")
        self.assertIn("no-store", resposta.headers["Cache-Control"])

    def test_confirmacao_exige_token_csrf(self):
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.operador)
        resposta = cliente.post(reverse("confirmar"))
        self.assertEqual(resposta.status_code, 403)
        self.assertFalse(Movimentacao.objects.exists())

    def test_falha_ao_salvar_sessao_retorna_indisponibilidade(self):
        salvar_original = SessionStore.save

        def salvar_sessao(sessao, must_create=False):
            if not must_create:
                raise OperationalError("Falha simulada ao salvar a sessão")
            return salvar_original(sessao, must_create=True)

        with (
            patch.object(SessionStore, "save", salvar_sessao),
            self.assertLogs("operacoes.middleware", level="WARNING"),
        ):
            resposta = self.client.post(reverse("login"), {
                "username": "operador", "password": "Senha de teste 248",
            })

        self.assertContains(resposta, "Painel indisponível", status_code=503)
        self.assertNotIn(settings.SESSION_COOKIE_NAME, resposta.cookies)
