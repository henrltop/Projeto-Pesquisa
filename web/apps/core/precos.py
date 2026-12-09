"""Custo estimado das chamadas de IA e resumo de gastos -- ponto unico do calculo.

Regra unica (classificacao e metadados): so tem custo o modelo que esta em
settings.OPENAI_PRECOS_POR_MODELO, pelo preco do modelo que fez cada chamada. Modelo
fora da tabela (local/institucional, via OpenWebUI ou Ollama) fica SEM CUSTO (None) e
aparece separado -- nunca e cobrado por um preco "parecido".

Quem usa: a busca (apps.core.tasks), os metadados (DocumentMetadata.custo_estimado_usd),
o painel (/app/) e o comando `analise_gastos` -- os dois ultimos via resumo_gastos(),
para mostrarem exatamente os mesmos numeros.
"""
from __future__ import annotations

from decimal import Decimal

from django.conf import settings

_UM_MILHAO = Decimal(1_000_000)
_CENTAVO_DE_DOLAR = Decimal("0.0001")


def _tabela() -> dict:
    return getattr(settings, "OPENAI_PRECOS_POR_MODELO", {})


def tem_preco(modelo: str | None) -> bool:
    return bool(modelo) and modelo in _tabela()


def preco_do_modelo(modelo: str | None) -> tuple[Decimal, Decimal] | None:
    """(input, output) em USD por 1 milhao de tokens, ou None se o modelo nao tem preco."""
    if not tem_preco(modelo):
        return None
    entrada, saida = _tabela()[modelo]
    return Decimal(str(entrada)), Decimal(str(saida))


def custo_usd(tokens_input: int | None, tokens_output: int | None, modelo: str | None) -> Decimal | None:
    """Custo em USD das chamadas, ou None (sem custo) se o modelo nao tem preco."""
    preco = preco_do_modelo(modelo)
    if preco is None:
        return None
    entrada, saida = preco
    total = (Decimal(tokens_input or 0) / _UM_MILHAO) * entrada + (Decimal(tokens_output or 0) / _UM_MILHAO) * saida
    return total.quantize(_CENTAVO_DE_DOLAR)


def resumo_gastos() -> dict:
    """Resumo de gastos com IA, com o mesmo resultado no painel e no comando analise_gastos.

    - Classificacao: soma do custo gravado em cada busca (SearchJob.custo_estimado_usd,
      calculado na hora da busca com o preco do modelo usado).
    - Metadados: tokens de DocumentMetadata x preco do modelo que gerou cada um.
    - Por modelo: chamadas, tokens e custo (classificacao + metadados); modelo sem preco
      aparece com custo None ("sem custo").
    - Valores em reais pela cotacao de apps.core.cambio (None se indisponivel).
    """
    from django.db.models import Count, Sum
    from django.db.models.functions import TruncMonth

    from apps.documents.models import Classification, DocumentMetadata
    from apps.searches.models import SearchJob

    from .cambio import cotacao_usd_brl

    cotacao = cotacao_usd_brl()

    def em_reais(valor: Decimal | None) -> Decimal | None:
        if valor is None or cotacao is None:
            return None
        return (valor * cotacao["valor"]).quantize(Decimal("0.01"))

    jobs = SearchJob.objects.all()
    com_custo = jobs.exclude(custo_estimado_usd=None)
    total_buscas = jobs.count()
    buscas_com_custo = com_custo.count()

    por_modelo: dict[str, dict] = {}

    def linha(modelo: str) -> dict:
        return por_modelo.setdefault(modelo, {
            "modelo_ia": modelo, "tem_preco": tem_preco(modelo),
            "classificacoes": 0, "metadados": 0, "tin": 0, "tout": 0, "custo_usd": Decimal("0"),
        })

    # ---- classificacao ----
    for r in (Classification.objects.exclude(modelo_ia="").values("modelo_ia")
              .annotate(n=Count("id"), tin=Sum("tokens_input"), tout=Sum("tokens_output"))):
        item = linha(r["modelo_ia"])
        item["classificacoes"] += r["n"]
        item["tin"] += r["tin"] or 0
        item["tout"] += r["tout"] or 0

    # Cada busca usa um unico classificador: o custo gravado nela vai para o modelo dela.
    modelo_da_busca = dict(
        Classification.objects.exclude(search_job=None).exclude(modelo_ia="")
        .values_list("search_job_id", "modelo_ia").distinct()
    )
    gasto_classificacao = Decimal("0")
    for job_id, custo in com_custo.values_list("id", "custo_estimado_usd"):
        gasto_classificacao += custo
        if job_id in modelo_da_busca:
            linha(modelo_da_busca[job_id])["custo_usd"] += custo

    # ---- metadados ----
    gasto_metadados = Decimal("0")
    for r in (DocumentMetadata.objects.exclude(modelo_ia="").values("modelo_ia")
              .annotate(n=Count("id"), tin=Sum("tokens_input"), tout=Sum("tokens_output"))):
        item = linha(r["modelo_ia"])
        item["metadados"] += r["n"]
        item["tin"] += r["tin"] or 0
        item["tout"] += r["tout"] or 0
        custo = custo_usd(r["tin"], r["tout"], r["modelo_ia"])
        if custo is not None:
            item["custo_usd"] += custo
            gasto_metadados += custo

    modelos = []
    for item in por_modelo.values():
        if not item["tem_preco"]:
            item["custo_usd"] = None
        item["custo_brl"] = em_reais(item["custo_usd"])
        modelos.append(item)
    modelos.sort(key=lambda m: (not m["tem_preco"], -(m["classificacoes"] + m["metadados"])))

    gasto_classificacao = gasto_classificacao.quantize(_CENTAVO_DE_DOLAR)
    gasto_metadados = gasto_metadados.quantize(_CENTAVO_DE_DOLAR)
    gasto_total = gasto_classificacao + gasto_metadados
    custo_medio_busca = (
        (gasto_classificacao / buscas_com_custo).quantize(_CENTAVO_DE_DOLAR) if buscas_com_custo else None
    )

    por_mes = []
    acumulado = Decimal("0")
    for r in (com_custo.annotate(mes=TruncMonth("created_at")).values("mes")
              .annotate(buscas=Count("id"), gasto=Sum("custo_estimado_usd")).order_by("mes")):
        acumulado += r["gasto"] or Decimal("0")
        por_mes.append({**r, "acumulado": acumulado,
                        "gasto_brl": em_reais(r["gasto"]), "acumulado_brl": em_reais(acumulado)})

    tokens_class = Classification.objects.aggregate(tin=Sum("tokens_input"), tout=Sum("tokens_output"))
    tokens_meta = DocumentMetadata.objects.aggregate(tin=Sum("tokens_input"), tout=Sum("tokens_output"))

    return {
        "gasto_total": gasto_total,
        "gasto_total_brl": em_reais(gasto_total),
        "gasto_classificacao": gasto_classificacao,
        "gasto_classificacao_brl": em_reais(gasto_classificacao),
        "gasto_metadados": gasto_metadados,
        "gasto_metadados_brl": em_reais(gasto_metadados),
        "total_buscas": total_buscas,
        "buscas_com_custo": buscas_com_custo,
        "buscas_sem_custo": total_buscas - buscas_com_custo,
        "custo_medio_busca": custo_medio_busca,
        "custo_medio_busca_brl": em_reais(custo_medio_busca),
        "tokens_class_in": tokens_class["tin"] or 0,
        "tokens_class_out": tokens_class["tout"] or 0,
        "tokens_metadados_in": tokens_meta["tin"] or 0,
        "tokens_metadados_out": tokens_meta["tout"] or 0,
        "gasto_por_modelo": modelos,
        "gasto_por_mes": por_mes,
        "cotacao": cotacao,
    }
