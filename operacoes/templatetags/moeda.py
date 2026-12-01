from django import template


register = template.Library()


@register.filter
def reais(centavos):
    inteiro, fracao = divmod(abs(centavos), 100)
    sinal = "−" if centavos < 0 else ""
    milhares = f"{inteiro:,}".replace(",", ".")
    return f"{sinal}R$ {milhares},{fracao:02d}"
