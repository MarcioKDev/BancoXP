import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from math import ceil
from statistics import median
from threading import Barrier
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase, tag

from operacoes.models import Cliente, Conta, Movimentacao
from operacoes.services import (
    BancoOcupado,
    ChaveConflitante,
    SaldoInsuficiente,
    registrar_movimentacao,
)


class MovimentacaoTest(TestCase):
    def setUp(self):
        self.operador = get_user_model().objects.create_user(username="operador")
        cliente = Cliente.objects.create(nome="Marina Costa")
        self.conta = Conta.objects.create(
            cliente=cliente, numero="0231-5", tipo=Conta.Tipo.CORRENTE
        )

    def test_reenvio_recupera_o_mesmo_lancamento(self):
        dados = dict(
            conta_id=self.conta.pk,
            tipo=Movimentacao.Tipo.CREDITO,
            valor_centavos=10000,
            operador=self.operador,
            chave=uuid4(),
        )
        primeiro = registrar_movimentacao(**dados)
        segundo = registrar_movimentacao(**dados)

        self.assertEqual(primeiro.pk, segundo.pk)
        self.assertEqual(Movimentacao.objects.count(), 1)
        self.conta.refresh_from_db()
        self.assertEqual(self.conta.saldo_centavos, 10000)

    def test_chave_reutilizada_com_valor_ou_operador_diferente(self):
        dados = dict(
            conta_id=self.conta.pk,
            tipo=Movimentacao.Tipo.CREDITO,
            valor_centavos=10000,
            operador=self.operador,
            chave=uuid4(),
        )
        registrar_movimentacao(**dados)
        outro_operador = get_user_model().objects.create_user(username="outro")

        for alteracao in ({"valor_centavos": 5000}, {"operador": outro_operador}):
            with self.subTest(alteracao=alteracao), self.assertRaises(ChaveConflitante):
                registrar_movimentacao(**(dados | alteracao))

        self.assertEqual(Movimentacao.objects.count(), 1)
        self.conta.refresh_from_db()
        self.assertEqual(self.conta.saldo_centavos, 10000)

    def test_falha_ao_atualizar_saldo_desfaz_lancamento(self):
        with (
            patch.object(Conta, "save", side_effect=RuntimeError("Falha simulada")),
            self.assertRaisesRegex(RuntimeError, "Falha simulada"),
        ):
            registrar_movimentacao(
                conta_id=self.conta.pk,
                tipo=Movimentacao.Tipo.CREDITO,
                valor_centavos=10000,
                operador=self.operador,
                chave=uuid4(),
            )

        self.assertFalse(Movimentacao.objects.exists())
        self.conta.refresh_from_db()
        self.assertEqual(self.conta.saldo_centavos, 0)

    def test_restricoes_de_saldo_e_valor_no_banco(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Conta.objects.filter(pk=self.conta.pk).update(saldo_centavos=-1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Movimentacao.objects.create(
                conta=self.conta,
                tipo=Movimentacao.Tipo.CREDITO,
                valor_centavos=0,
                operador=self.operador,
                chave=uuid4(),
            )


class ConcorrenciaTest(TransactionTestCase):
    def setUp(self):
        self.operador = get_user_model().objects.create_user(username="operador")
        cliente = Cliente.objects.create(nome="Marina Costa")
        self.conta = Conta.objects.create(
            cliente=cliente, numero="0231-5", tipo=Conta.Tipo.CORRENTE
        )
        registrar_movimentacao(
            conta_id=self.conta.pk,
            tipo=Movimentacao.Tipo.CREDITO,
            valor_centavos=10000,
            operador=self.operador,
            chave=uuid4(),
        )

    def executar_em_paralelo(self, quantidade, operacao):
        inicio = Barrier(quantidade)

        def iniciar(indice):
            try:
                inicio.wait(timeout=5)
                return operacao(indice)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=quantidade) as executor:
            return list(executor.map(iniciar, range(quantidade)))

    def test_apenas_um_debito_concorrente_e_aceito(self):
        def debitar(_):
            try:
                registrar_movimentacao(
                    conta_id=self.conta.pk,
                    tipo=Movimentacao.Tipo.DEBITO,
                    valor_centavos=8000,
                    operador=self.operador,
                    chave=uuid4(),
                )
                return "aceito"
            except SaldoInsuficiente as erro:
                return erro.saldo_centavos

        resultados = self.executar_em_paralelo(2, debitar)
        self.assertCountEqual(resultados, ("aceito", 2000))

        self.conta.refresh_from_db()
        self.assertEqual(self.conta.saldo_centavos, 2000)
        self.assertEqual(
            Movimentacao.objects.filter(tipo=Movimentacao.Tipo.DEBITO).count(), 1
        )

    def test_espera_limitada_permite_reenviar_apos_liberacao(self):
        dados = dict(
            conta_id=self.conta.pk,
            tipo=Movimentacao.Tipo.DEBITO,
            valor_centavos=8000,
            operador=self.operador,
            chave=uuid4(),
        )
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA busy_timeout")
            espera_anterior = cursor.fetchone()[0]
            cursor.execute("PRAGMA busy_timeout = 50")

        try:
            with closing(sqlite3.connect(connection.settings_dict["NAME"])) as outra:
                outra.execute("BEGIN IMMEDIATE")
                self.conta.refresh_from_db()
                self.assertEqual(self.conta.saldo_centavos, 10000)

                with self.assertRaises(BancoOcupado):
                    registrar_movimentacao(**dados)
        finally:
            with connection.cursor() as cursor:
                cursor.execute(f"PRAGMA busy_timeout = {espera_anterior}")

        self.assertFalse(Movimentacao.objects.filter(chave=dados["chave"]).exists())
        registrar_movimentacao(**dados)
        self.conta.refresh_from_db()
        self.assertEqual(self.conta.saldo_centavos, 2000)
        self.assertEqual(Movimentacao.objects.filter(chave=dados["chave"]).count(), 1)

    @tag("carga")
    def test_carga_de_lancamentos_em_quatro_contas(self):
        contas = [self.conta.pk]
        for numero in range(3):
            conta = Conta.objects.create(
                cliente_id=self.conta.cliente_id,
                tipo=Conta.Tipo.CORRENTE,
                numero=f"carga-{numero}",
            )
            contas.append(conta.pk)
            registrar_movimentacao(
                conta_id=conta.pk,
                tipo=Movimentacao.Tipo.CREDITO,
                valor_centavos=10000,
                operador=self.operador,
                chave=uuid4(),
            )

        def registrar_lote(indice):
            duracoes = []
            ocupacoes = 0
            for _ in range(15):
                inicio = perf_counter()
                try:
                    registrar_movimentacao(
                        conta_id=contas[indice % len(contas)],
                        tipo=Movimentacao.Tipo.DEBITO,
                        valor_centavos=100,
                        operador=self.operador,
                        chave=uuid4(),
                    )
                except BancoOcupado:
                    ocupacoes += 1
                duracoes.append((perf_counter() - inicio) * 1000)
            return duracoes, ocupacoes

        inicio = perf_counter()
        lotes = self.executar_em_paralelo(8, registrar_lote)
        tempo_total = (perf_counter() - inicio) * 1000
        tempos = sorted(tempo for duracoes, _ in lotes for tempo in duracoes)
        ocupacoes = sum(ocupacoes for _, ocupacoes in lotes)
        confirmados = Movimentacao.objects.filter(tipo=Movimentacao.Tipo.DEBITO).count()
        saldo = sum(Conta.objects.values_list("saldo_centavos", flat=True))

        self.assertGreater(confirmados, 0)
        self.assertEqual(confirmados + ocupacoes, 120)
        self.assertEqual(saldo, 40000 - confirmados * 100)

        p95 = tempos[ceil(len(tempos) * 0.95) - 1]
        print(
            f"Carga local: {confirmados}/120 confirmados, {ocupacoes} ocupados. "
            f"Total {tempo_total:.1f} ms, mediana {median(tempos):.1f} ms, "
            f"p95 {p95:.1f} ms, maior {tempos[-1]:.1f} ms."
        )
