"""Estima quanto ja foi gasto com IA (OpenAI) nas buscas rodadas.

Usa os campos ja gravados por busca (custo_estimado_usd) e por classificacao
(tokens_input/tokens_output), entao nao recalcula nada que a pipeline nao
tenha registrado. Buscas rodadas via OpenWebUI/institucional ficam com
custo_estimado_usd = None (a pipeline nao cobra preco delas) e aparecem
separadas, para nao inflar nem esconder o gasto real em dolares.

Uso:
  python manage.py analise_gastos
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db.models import Count, Sum
from django.db.models.functions import TruncMonth

from apps.documents.models import Classification
from apps.searches.models import SearchJob


class Command(BaseCommand):
    help = "Resumo de gasto estimado em USD x numero de buscas realizadas."

    def handle(self, *args, **opts):
        jobs = SearchJob.objects.all()
        total_buscas = jobs.count()
        if not total_buscas:
            self.stdout.write("Nenhuma busca cadastrada ainda.")
            return

        com_custo = jobs.exclude(custo_estimado_usd=None)
        sem_custo = jobs.filter(custo_estimado_usd=None)
        n_com_custo = com_custo.count()
        n_sem_custo = sem_custo.count()

        agregado = com_custo.aggregate(total=Sum("custo_estimado_usd"))
        total_usd = agregado["total"] or 0

        tokens = Classification.objects.aggregate(
            tin=Sum("tokens_input"), tout=Sum("tokens_output"),
        )
        tokens_in = tokens["tin"] or 0
        tokens_out = tokens["tout"] or 0

        self.stdout.write(self.style.SUCCESS("\n=== GASTOS EM PRODUCAO ==="))
        self.stdout.write(f"Total de buscas cadastradas: {total_buscas}")
        self.stdout.write(f"  - com custo rastreado (OpenAI):        {n_com_custo}")
        self.stdout.write(f"  - sem custo (OpenWebUI/institucional):  {n_sem_custo}")
        self.stdout.write(f"\nGasto estimado total: US$ {total_usd:.4f}")
        if n_com_custo:
            self.stdout.write(f"Custo medio por busca (OpenAI): US$ {total_usd / n_com_custo:.4f}")
        self.stdout.write(f"Tokens de entrada (todas as classificacoes): {tokens_in:,}")
        self.stdout.write(f"Tokens de saida  (todas as classificacoes): {tokens_out:,}")

        # ---- por modelo ----
        por_modelo = (
            Classification.objects
            .exclude(modelo_ia="")
            .values("modelo_ia")
            .annotate(
                docs=Count("id"),
                tin=Sum("tokens_input"),
                tout=Sum("tokens_output"),
            )
            .order_by("-docs")
        )
        if por_modelo:
            self.stdout.write("\nPor modelo de IA (documentos classificados):")
            for row in por_modelo:
                self.stdout.write(
                    f"  {row['modelo_ia']:<25} docs={row['docs']:>6}  "
                    f"tokens_in={row['tin'] or 0:>10,}  tokens_out={row['tout'] or 0:>10,}"
                )

        # ---- evolucao mensal ----
        por_mes = (
            com_custo
            .annotate(mes=TruncMonth("created_at"))
            .values("mes")
            .annotate(buscas=Count("id"), gasto=Sum("custo_estimado_usd"))
            .order_by("mes")
        )
        if por_mes:
            self.stdout.write("\nEvolucao mensal (buscas com custo rastreado):")
            acumulado = 0
            for row in por_mes:
                acumulado += row["gasto"] or 0
                self.stdout.write(
                    f"  {row['mes'].strftime('%Y-%m')}: "
                    f"{row['buscas']:>3} buscas, US$ {row['gasto'] or 0:.4f} "
                    f"(acumulado US$ {acumulado:.4f})"
                )
