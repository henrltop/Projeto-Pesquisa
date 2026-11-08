from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.db.models.functions import TruncMonth
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from apps.core.precos import custo_usd
from apps.documents.models import Classification, Document, DocumentMetadata
from apps.reviews.models import Review
from apps.reviews.queries import fila_pendentes_qs
from apps.searches.models import SearchJob

from .concordancia import montar_concordancia


@login_required
@never_cache
def home(request):
    buscas_recentes = (
        SearchJob.objects.select_related("criado_por").order_by("-created_at")[:8]
    )
    total_docs = Document.objects.count()
    total_relevantes = Classification.objects.filter(
        classificacao=Classification.Classificacao.RELEVANTE,
    ).values("document").distinct().count()
    # Mesma query da fila de revisao, para o KPI nunca divergir dela.
    total_duvidosos_pendentes = fila_pendentes_qs().count()
    total_revisados = Review.objects.count()

    por_tipo = (
        Classification.objects.filter(classificacao=Classification.Classificacao.RELEVANTE)
        .exclude(tipo_ato="")
        .values("tipo_ato").annotate(total=Count("id")).order_by("-total")[:10]
    )

    # ---- Heatmap: relevantes por (tipo_ato x ano) ----
    heatmap = _construir_heatmap()

    ctx = {
        "buscas_recentes": buscas_recentes,
        "total_docs": total_docs,
        "total_relevantes": total_relevantes,
        "total_duvidosos_pendentes": total_duvidosos_pendentes,
        "total_revisados": total_revisados,
        "por_tipo": por_tipo,
        "heatmap": heatmap,
    }
    ctx.update(_metricas_gasto())
    ctx["concordancia"] = montar_concordancia()
    return render(request, "dashboard/home.html", ctx)


def _construir_heatmap():
    """Monta matriz (tipo_ato x ano) de contagem de relevantes.

    Normaliza o tipo_ato para uns poucos rotulos comuns e agrupa o resto como 'Outros'.
    Retorna dict: {
        tipos: ["Decreto", "Lei", ...],
        anos:  [1961, 1962, ..., 2008],
        rows:  [ { tipo, cells: [ {ano, total, intensidade(0..5)} , ... ] }, ... ],
        max_total, total_geral, ano_min, ano_max,
    }
    """
    qs = (
        Classification.objects
        .filter(classificacao=Classification.Classificacao.RELEVANTE)
        .exclude(tipo_ato="")
        .values("tipo_ato", "document__ano")
        .annotate(total=Count("id"))
    )
    if not qs:
        return None

    # normalizacao simples: primeiro token em minusculas → mapa
    MAPA = {
        "lei":        "Lei",
        "decreto":    "Decreto",
        "portaria":   "Portaria",
        "resolucao":  "Resolucao",
        "resolução":  "Resolucao",
        "parecer":    "Parecer",
        "convenio":   "Convenio",
        "convênio":   "Convenio",
    }

    def classifica(raw: str) -> str:
        t = (raw or "").strip().lower()
        for chave, label in MAPA.items():
            if t.startswith(chave):
                return label
        return "Outros"

    # matriz
    matriz: dict[str, dict[int, int]] = {}
    anos_set: set[int] = set()
    for r in qs:
        tipo = classifica(r["tipo_ato"])
        ano = r["document__ano"]
        if not ano:
            continue
        matriz.setdefault(tipo, {})
        matriz[tipo][ano] = matriz[tipo].get(ano, 0) + r["total"]
        anos_set.add(ano)

    if not anos_set:
        return None

    ano_min, ano_max = min(anos_set), max(anos_set)
    anos = list(range(ano_min, ano_max + 1))

    # ordem fixa: principais primeiro, Outros por ultimo
    ordem = ["Decreto", "Portaria", "Resolucao", "Parecer", "Lei", "Convenio", "Outros"]
    tipos = [t for t in ordem if t in matriz]

    max_total = 0
    for linha in matriz.values():
        for v in linha.values():
            if v > max_total:
                max_total = v

    def intensidade(v: int) -> int:
        if v <= 0 or max_total <= 0:
            return 0
        # 0..5 em escala log para nao achatar caudas
        import math
        ratio = math.log1p(v) / math.log1p(max_total)
        return max(1, min(5, int(round(ratio * 5))))

    rows = []
    total_geral = 0
    for tipo in tipos:
        linha = matriz.get(tipo, {})
        cells = []
        for ano in anos:
            total = linha.get(ano, 0)
            total_geral += total
            cells.append({"ano": ano, "total": total, "intensidade": intensidade(total)})
        rows.append({"tipo": tipo, "cells": cells})

    # marca de decada para o eixo x
    ticks_decada = [a for a in anos if a % 10 == 0]

    return {
        "tipos": tipos,
        "anos": anos,
        "rows": rows,
        "max_total": max_total,
        "total_geral": total_geral,
        "ano_min": ano_min,
        "ano_max": ano_max,
        "ticks_decada": ticks_decada,
    }


def _metricas_gasto() -> dict:
    """Gasto estimado em USD com IA, para a secao "Gastos com IA" da home do painel.

    Mesma logica do comando `analise_gastos` (classificacao, por SearchJob.custo_estimado_usd)
    somada ao gasto da extracao de metadados (por token, DocumentMetadata) — que o comando
    original nao contava. Os dois usam o preco do modelo que fez cada chamada
    (apps.core.precos), entao a soma continua certa quando o modelo padrao muda.
    """
    jobs = SearchJob.objects.all()
    com_custo = jobs.exclude(custo_estimado_usd=None)
    total_buscas = jobs.count()
    buscas_com_custo = com_custo.count()
    buscas_sem_custo = total_buscas - buscas_com_custo

    gasto_classificacao = com_custo.aggregate(total=Sum("custo_estimado_usd"))["total"] or Decimal("0")

    tokens_class = Classification.objects.aggregate(tin=Sum("tokens_input"), tout=Sum("tokens_output"))
    tokens_metadados = DocumentMetadata.objects.aggregate(tin=Sum("tokens_input"), tout=Sum("tokens_output"))

    # Cada modelo pelo seu preco: trocar de modelo nao reprecifica os metadados antigos.
    gasto_metadados = sum(
        (
            custo_usd(row["tin"], row["tout"], row["modelo_ia"])
            for row in DocumentMetadata.objects.values("modelo_ia").annotate(
                tin=Sum("tokens_input"), tout=Sum("tokens_output")
            )
        ),
        Decimal("0"),
    ).quantize(Decimal("0.0001"))

    gasto_total = (gasto_classificacao + gasto_metadados).quantize(Decimal("0.0001"))
    custo_medio_busca = (
        (gasto_classificacao / buscas_com_custo).quantize(Decimal("0.0001")) if buscas_com_custo else None
    )

    por_modelo = (
        Classification.objects.exclude(modelo_ia="")
        .values("modelo_ia")
        .annotate(docs=Count("id"), tin=Sum("tokens_input"), tout=Sum("tokens_output"))
        .order_by("-docs")
    )

    por_mes = []
    acumulado = Decimal("0")
    evolucao_qs = (
        com_custo.annotate(mes=TruncMonth("created_at"))
        .values("mes")
        .annotate(buscas=Count("id"), gasto=Sum("custo_estimado_usd"))
        .order_by("mes")
    )
    for row in evolucao_qs:
        acumulado += row["gasto"] or Decimal("0")
        por_mes.append({**row, "acumulado": acumulado})

    return {
        "gasto_total": gasto_total,
        "gasto_classificacao": gasto_classificacao,
        "gasto_metadados": gasto_metadados,
        "total_buscas": total_buscas,
        "buscas_com_custo": buscas_com_custo,
        "buscas_sem_custo": buscas_sem_custo,
        "custo_medio_busca": custo_medio_busca,
        "tokens_class_in": tokens_class["tin"] or 0,
        "tokens_class_out": tokens_class["tout"] or 0,
        "tokens_metadados_in": tokens_metadados["tin"] or 0,
        "tokens_metadados_out": tokens_metadados["tout"] or 0,
        "gasto_por_modelo": por_modelo,
        "gasto_por_mes": por_mes,
    }
