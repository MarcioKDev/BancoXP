from django.conf import settings
from django.db import models
from django.utils import timezone


class Cliente(models.Model):
    nome = models.CharField(max_length=120)

    class Meta:
        ordering = ("nome", "pk")

    def __str__(self):
        return self.nome


class Conta(models.Model):
    class Tipo(models.TextChoices):
        CORRENTE = "corrente", "Conta corrente"
        POUPANCA = "poupanca", "Poupança"

    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT, related_name="contas"
    )
    numero = models.CharField(max_length=20, unique=True)
    tipo = models.CharField(max_length=8, choices=Tipo.choices)
    saldo_centavos = models.BigIntegerField(default=0)

    class Meta:
        ordering = ("numero",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(saldo_centavos__gte=0),
                name="conta_saldo_nao_negativo",
            ),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.numero}"


class Movimentacao(models.Model):
    class Tipo(models.TextChoices):
        CREDITO = "credito", "Crédito"
        DEBITO = "debito", "Débito"

    conta = models.ForeignKey(
        Conta, on_delete=models.PROTECT, related_name="movimentacoes"
    )
    tipo = models.CharField(max_length=7, choices=Tipo.choices)
    valor_centavos = models.BigIntegerField()
    registrado_em = models.DateTimeField(default=timezone.now)
    operador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    chave = models.UUIDField(unique=True)

    class Meta:
        ordering = ("-registrado_em", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valor_centavos__gt=0),
                name="movimentacao_valor_positivo",
            ),
            models.CheckConstraint(
                condition=models.Q(tipo__in=("credito", "debito")),
                name="movimentacao_tipo_valido",
            ),
        ]
        indexes = [
            models.Index(
                fields=("conta", "registrado_em"), name="movimentacao_conta_data"
            ),
        ]
