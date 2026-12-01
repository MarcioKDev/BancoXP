from functools import wraps
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import BigIntegerField, Case, F, Subquery, Sum, When
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .forms import HistoricoForm, LancamentoForm
from .models import Cliente, Movimentacao
from .services import BancoOcupado, ChaveConflitante, SaldoInsuficiente, registrar_movimentacao
from .templatetags.moeda import reais


def operador_necessario(view):
    @wraps(view)
    @never_cache
    @login_required
    def verificar(request, *args, **kwargs):
        if request.user.is_superuser or request.user.groups.filter(name="Operadores").exists():
            return view(request, *args, **kwargs)
        return render(request, "operacoes/indisponivel.html", {"sem_permissao": True}, status=403)

    return verificar


def identificar_pk(valor):
    if valor and valor.isascii() and valor.isdigit() and len(valor) <= 18:
        return int(valor)
    return None


def url_painel(**parametros):
    query = urlencode({campo: valor for campo, valor in parametros.items() if valor})
    base = reverse("painel")
    return f"{base}?{query}" if query else base


def contexto_painel(request, cliente=None):
    busca = request.GET.get("q", "").strip()[:100]
    clientes = Cliente.objects.order_by("nome", "pk")
    if busca:
        identificador = identificar_pk(busca)
        clientes = clientes.filter(pk=identificador) if identificador is not None else clientes.filter(nome__icontains=busca)
    clientes = list(clientes[:30])

    if cliente is None:
        cliente_id = request.GET.get("cliente")
        if cliente_id:
            cliente = get_object_or_404(Cliente, pk=identificar_pk(cliente_id))
        elif clientes:
            cliente = clientes[0]

    contexto = {"cliente": cliente, "clientes": clientes, "busca": busca}
    if cliente is None:
        return contexto

    # O saldo e o último ID de lançamento vêm da mesma leitura.
    ultimo_lancamento = Movimentacao.objects.order_by("-pk").values("pk")[:1]
    contas = list(cliente.contas.annotate(ultimo_id=Subquery(ultimo_lancamento)).order_by("numero"))
    ultimo_id = contas[0].ultimo_id if contas else None
    conta_id = identificar_pk(request.GET.get("conta"))
    conta_atual = next((conta.pk for conta in contas if conta.pk == conta_id), None)
    tipo = request.GET.get("tipo", "")
    tipo_atual = tipo if tipo in Movimentacao.Tipo.values else ""
    movimentos = Movimentacao.objects.filter(conta__cliente=cliente, pk__lte=ultimo_id or 0)
    extrato = movimentos.select_related("conta").order_by("-registrado_em", "-pk")
    if conta_atual is not None:
        extrato = extrato.filter(conta_id=conta_atual)
    if tipo_atual:
        extrato = extrato.filter(tipo=tipo_atual)
    pagina = Paginator(extrato, 10).get_page(request.GET.get("pagina"))

    abrir = request.GET.get("abrir", "")
    quando = request.GET.get("quando", "")
    saldo_historico = None
    horario_historico = None
    historico_erro = ""
    if quando:
        historico = HistoricoForm({"quando": quando})
        if historico.is_valid():
            horario_historico = historico.cleaned_data["quando"]
            variacao = Case(
                When(tipo=Movimentacao.Tipo.DEBITO, then=-F("valor_centavos")),
                default=F("valor_centavos"),
                output_field=BigIntegerField(),
            )
            saldo_historico = movimentos.filter(registrado_em__lte=horario_historico).aggregate(
                saldo=Sum(variacao, default=0),
            )["saldo"]
        else:
            historico_erro = historico.errors["quando"][0]

    filtros = {"cliente": cliente.pk, "q": busca, "conta": conta_atual, "tipo": tipo_atual}
    contexto.update(
        contas=contas,
        saldo_total=sum(conta.saldo_centavos for conta in contas),
        conta_atual=conta_atual,
        tipo_atual=tipo_atual,
        movimentos=pagina,
        abrir=abrir,
        quando=quando,
        saldo_historico=saldo_historico,
        horario_historico=horario_historico,
        historico_erro=historico_erro,
        pagina_anterior=url_painel(**filtros, pagina=pagina.previous_page_number()) if pagina.has_previous() else "",
        pagina_proxima=url_painel(**filtros, pagina=pagina.next_page_number()) if pagina.has_next() else "",
        destaque_id=identificar_pk(request.GET.get("destaque")),
    )
    if abrir == "lancamento":
        contexto.update(etapa="lancamento", formulario=LancamentoForm(cliente=cliente))
    return contexto


def tela_lancamento(request, cliente, formulario, *, etapa="lancamento", status=200, **detalhes):
    contexto = contexto_painel(request, cliente)
    contexto.update(etapa=etapa, formulario=formulario, **detalhes)
    return render(request, "operacoes/painel.html", contexto, status=status)


def dados_revisao(formulario):
    conta = formulario.cleaned_data["conta"]
    tipo = formulario.cleaned_data["tipo"]
    valor = formulario.cleaned_data["valor"]
    variacao = -valor if tipo == Movimentacao.Tipo.DEBITO else valor
    return {
        "revisao": {
            "conta": conta,
            "tipo": Movimentacao.Tipo(tipo).label,
            "valor_centavos": valor,
            "saldo_disponivel": conta.saldo_centavos,
            "saldo_previsto": conta.saldo_centavos + variacao,
        },
        "data_confirma": {
            "conta": conta.pk,
            "tipo": tipo,
            "valor": formulario.data["valor"],
            "chave": formulario.cleaned_data["chave"],
        },
    }


@require_GET
@operador_necessario
def painel(request):
    return render(request, "operacoes/painel.html", contexto_painel(request))


@require_POST
@operador_necessario
def revisar(request):
    cliente = get_object_or_404(Cliente, pk=identificar_pk(request.POST.get("cliente")))
    formulario = LancamentoForm(request.POST, cliente=cliente)
    if request.POST.get("editar") == "1":
        return tela_lancamento(request, cliente, formulario)

    if not formulario.is_valid():
        return tela_lancamento(request, cliente, formulario, status=400)

    dados = dados_revisao(formulario)
    revisao = dados["revisao"]
    if revisao["saldo_previsto"] < 0:
        formulario.add_error("valor", f"Saldo insuficiente. Disponível na conta: {reais(revisao['saldo_disponivel'])}.")
        return tela_lancamento(request, cliente, formulario, status=400)

    return tela_lancamento(request, cliente, formulario, etapa="revisao", **dados)


@require_POST
@operador_necessario
def confirmar(request):
    cliente = get_object_or_404(Cliente, pk=identificar_pk(request.POST.get("cliente")))
    formulario = LancamentoForm(request.POST, cliente=cliente)
    if not formulario.is_valid():
        return tela_lancamento(request, cliente, formulario, status=400)

    dados = formulario.cleaned_data
    try:
        mov = registrar_movimentacao(
            conta_id=dados["conta"].pk,
            tipo=dados["tipo"],
            valor_centavos=dados["valor"],
            operador=request.user,
            chave=dados["chave"],
        )
    except SaldoInsuficiente as erro:
        formulario.add_error("valor", f"Saldo insuficiente. Disponível na conta: {reais(erro.saldo_centavos)}.")
        return tela_lancamento(request, cliente, formulario, status=409)
    except ChaveConflitante:
        formulario = LancamentoForm(cliente=cliente, initial={campo: request.POST[campo] for campo in ("conta", "tipo", "valor")})
        return tela_lancamento(
            request, cliente, formulario, status=409,
            erro_lancamento="Esta solicitação já foi usada em outro lançamento. Revise os dados para gerar um novo envio.",
        )
    except BancoOcupado:
        resposta = tela_lancamento(
            request, cliente, formulario, etapa="revisao", status=503, temporario=True,
            erro_lancamento="O banco está ocupado. Aguarde alguns segundos e tente novamente.",
            **dados_revisao(formulario),
        )
        resposta["Retry-After"] = "2"
        return resposta

    messages.success(request, f"{mov.get_tipo_display()} de {reais(mov.valor_centavos)} registrado na conta {mov.conta.numero}.")
    return redirect(url_painel(cliente=cliente.pk, destaque=mov.pk))
