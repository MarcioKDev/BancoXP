from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core.paginator import Paginator
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from operacoes.models import Cliente, Conta, Movimentacao
from operacoes.services import BancoOcupado, registrar_movimentacao


class PainelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.operador = User.objects.create_user("operador")
        cls.operador.groups.add(Group.objects.create(name="Operadores"))
        cls.cliente = Cliente.objects.create(nome="Marina Costa")
        cls.conta = Conta.objects.create(cliente=cls.cliente, numero="0231-5", tipo="corrente")
        cls.poupanca = Conta.objects.create(cliente=cls.cliente, numero="0246-3", tipo="poupanca")
        exemplo = [
            (cls.conta, "credito", 10000, 9, 0),
            (cls.poupanca, "credito", 5000, 9, 10),
            (cls.conta, "debito", 3000, 10, 0),
        ]
        for conta, tipo, centavos, hora, minuto in exemplo:
            mov = registrar_movimentacao(
                conta_id=conta.pk, tipo=tipo, valor_centavos=centavos,
                operador=cls.operador, chave=uuid4(),
            )
            mov.registrado_em = datetime(2025, 3, 8, hora, minuto, tzinfo=ZoneInfo("America/Sao_Paulo"))
            mov.save(update_fields=["registrado_em"])

    def setUp(self):
        self.client.force_login(self.operador)

    def dados_debito(self, valor="20,00"):
        return {
            "cliente": self.cliente.pk, "conta": self.conta.pk,
            "tipo": "debito", "valor": valor, "chave": str(uuid4()),
        }

    def test_saldo_historico_inclui_instante_e_independe_do_filtro_do_extrato(self):
        resposta = self.client.get(reverse("painel"), {
            "cliente": self.cliente.pk, "quando": "2025-03-08T09:10:00",
            "conta": self.conta.pk, "tipo": "debito",
        })
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.context["saldo_total"], 12000)
        self.assertEqual(resposta.context["saldo_historico"], 15000)
        self.assertEqual(len(resposta.context["movimentos"]), 1)

    def test_revisao_nao_grava_e_confirmacao_repetida_so_grava_uma_vez(self):
        dados = self.dados_debito()
        resposta = self.client.post(reverse("revisar"), dados)
        self.assertEqual(resposta.context["etapa"], "revisao")
        self.assertEqual(resposta.context["revisao"]["saldo_previsto"], 5000)
        self.assertFalse(Movimentacao.objects.filter(chave=dados["chave"]).exists())

        gravacao = self.client.post(reverse("confirmar"), dados)
        self.assertIn("destaque=", gravacao.url)
        replay = self.client.post(reverse("confirmar"), dados)
        self.assertRedirects(replay, gravacao.url)
        self.assertEqual(Movimentacao.objects.filter(chave=dados["chave"]).count(), 1)
        self.conta.refresh_from_db()
        self.assertEqual(self.conta.saldo_centavos, 5000)

    def test_confirmacao_revalida_saldo_alterado_depois_da_revisao(self):
        dados = self.dados_debito("60,00")
        self.assertEqual(self.client.post(reverse("revisar"), dados).status_code, 200)
        registrar_movimentacao(
            conta_id=self.conta.pk, tipo="debito", valor_centavos=2000,
            operador=self.operador, chave=uuid4(),
        )

        resposta = self.client.post(reverse("confirmar"), dados)
        self.assertEqual(resposta.status_code, 409)
        self.assertIn("R$ 50,00", resposta.context["formulario"].errors["valor"][0])
        self.assertFalse(Movimentacao.objects.filter(chave=dados["chave"]).exists())

    def test_conta_e_validada_contra_o_cliente_selecionado(self):
        outro_cliente = Cliente.objects.create(nome="Rafael Alves")
        dados = self.dados_debito() | {"cliente": outro_cliente.pk}
        resposta = self.client.post(reverse("confirmar"), dados)
        self.assertEqual(resposta.status_code, 400)
        self.assertIn("conta", resposta.context["formulario"].errors)

    @patch("operacoes.views.registrar_movimentacao", side_effect=BancoOcupado())
    def test_erro_temporario_mantem_os_dados_da_confirmacao(self, _servico):
        dados = self.dados_debito()
        resposta = self.client.post(reverse("confirmar"), dados)
        self.assertEqual(resposta.status_code, 503)
        self.assertTrue(resposta.context["temporario"])
        dados_reenvio = resposta.context["data_confirma"]
        self.assertEqual(str(dados_reenvio["chave"]), dados["chave"])
        self.assertEqual(dados_reenvio["valor"], dados["valor"])

    def test_painel_protege_acesso_e_confirmacao_exige_post(self):
        self.assertEqual(self.client.get(reverse("confirmar")).status_code, 405)
        self.client.force_login(User.objects.create_user("leitor"))
        self.assertEqual(self.client.get(reverse("painel")).status_code, 403)
        self.client.logout()
        self.assertRedirects(self.client.get(reverse("painel")), "/entrar/?next=/")


class LeituraConcorrenteTest(TransactionTestCase):
    def test_saldo_extrato_e_historico_conferem_durante_outro_credito(self):
        operador = User.objects.create_user("operador")
        operador.groups.add(Group.objects.create(name="Operadores"))
        cliente = Cliente.objects.create(nome="Marina Costa")
        conta = Conta.objects.create(cliente=cliente, numero="0231-5", tipo="corrente")
        horario = datetime(2025, 3, 8, 9, tzinfo=ZoneInfo("America/Sao_Paulo"))

        def creditar(valor):
            with transaction.atomic():
                movimento = registrar_movimentacao(
                    conta_id=conta.pk,
                    tipo="credito",
                    valor_centavos=valor,
                    operador=operador,
                    chave=uuid4(),
                )
                movimento.registrado_em = horario
                movimento.save(update_fields=["registrado_em"])

        creditar(10000)
        self.client.force_login(operador)
        consulta = {"cliente": cliente.pk, "quando": "2025-03-08T09:30:00"}
        paginar = Paginator.get_page

        def creditar_em_outra_conexao():
            try:
                creditar(2500)
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as executor:
            def paginar_apos_credito(paginador, numero):
                executor.submit(creditar_em_outra_conexao).result(timeout=10)
                return paginar(paginador, numero)

            with patch.object(Paginator, "get_page", paginar_apos_credito):
                resposta = self.client.get(reverse("painel"), consulta)

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.context["saldo_total"], 10000)
        self.assertEqual(resposta.context["saldo_historico"], 10000)
        self.assertEqual(len(resposta.context["movimentos"]), 1)

        resposta_atualizada = self.client.get(reverse("painel"), consulta)
        self.assertEqual(resposta_atualizada.context["saldo_total"], 12500)
        self.assertEqual(resposta_atualizada.context["saldo_historico"], 12500)
        self.assertEqual(len(resposta_atualizada.context["movimentos"]), 2)
