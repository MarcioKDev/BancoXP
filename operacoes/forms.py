import re
from datetime import UTC
from uuid import uuid4

from django import forms
from django.utils import timezone

from .models import Conta, Movimentacao


class LancamentoForm(forms.Form):
    conta = forms.ModelChoiceField(
        queryset=Conta.objects.none(),
        empty_label="Selecione uma conta",
        label="Conta",
        error_messages={"invalid_choice": "Selecione uma conta deste cliente."},
    )
    tipo = forms.ChoiceField(
        choices=Movimentacao.Tipo.choices,
        label="Tipo de movimentação",
        widget=forms.RadioSelect,
    )
    valor = forms.CharField(
        label="Valor em reais",
        max_length=11,
        widget=forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "0,00"}),
    )
    chave = forms.UUIDField(initial=uuid4, widget=forms.HiddenInput)

    def __init__(self, *args, cliente, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["conta"].queryset = cliente.contas.order_by("numero")

    def clean_valor(self):
        valor = self.cleaned_data["valor"]
        if not re.fullmatch(r"[0-9]{1,8}([,.][0-9]{1,2})?", valor):
            raise forms.ValidationError("Informe o valor em reais, como 25,90.")

        inteiro, _, fracao = valor.replace(".", ",").partition(",")
        centavos = int(inteiro) * 100 + int(fracao.ljust(2, "0"))
        if centavos < 1:
            raise forms.ValidationError("Informe um valor maior que R$ 0,00.")
        return centavos


class HistoricoForm(forms.Form):
    quando = forms.DateTimeField(
        error_messages={"invalid": "Informe uma data e hora válidas."},
    )

    def clean_quando(self):
        try:
            quando = self.cleaned_data["quando"].astimezone(UTC)
            quando = quando.astimezone(timezone.get_current_timezone())
        except OverflowError as erro:
            raise forms.ValidationError("Informe uma data e hora válidas.") from erro
        if quando > timezone.now():
            raise forms.ValidationError("Escolha uma data e hora até o momento atual.")
        return quando
