"""Resumo do gasto estimado com IA -- os mesmos numeros da secao "Gastos com IA" do painel.

Usa apps.core.precos.resumo_gastos(), a mesma funcao do painel (/app/): classificacao
(custo gravado em cada busca) + extracao de metadados (tokens x preco do modelo).
Modelos fora da tabela de precos (locais/institucionais) aparecem como "sem custo".
Valores em reais pela cotacao de apps.core.cambio, quando disponivel.

Uso:
  python manage.py analise_gastos
"""
from __future__ import annotations

from django.core.management.base import BaseCommand

from apps.core.precos import resumo_gastos


def _usd(valor) -> str:
    return "-" if valor is None else f"US$ {valor:.4f}"


def _brl(valor) -> str:
    if valor is None:
        return ""
    if not valor:  # menos de 1 centavo
        return "  (~ R$ -)"
    return f"  (~ R$ {valor:.2f})"


class Command(BaseCommand):
    help = "Resumo de gasto estimado com IA (mesmos numeros do painel)."

    def handle(self, *args, **opts):
        r = resumo_gastos()
        if not r["total_buscas"] and not r["gasto_por_modelo"]:
            self.stdout.write("Nenhuma busca nem metadado registrado ainda.")
            return

        self.stdout.write(self.style.SUCCESS("\n=== GASTOS COM IA ==="))
        self.stdout.write(f"Gasto total estimado:      {_usd(r['gasto_total'])}{_brl(r['gasto_total_brl'])}")
        self.stdout.write(f"  - classificacao:         {_usd(r['gasto_classificacao'])}{_brl(r['gasto_classificacao_brl'])}"
                          f"   tokens {r['tokens_class_in']:,} + {r['tokens_class_out']:,}")
        self.stdout.write(f"  - metadados:             {_usd(r['gasto_metadados'])}{_brl(r['gasto_metadados_brl'])}"
                          f"   tokens {r['tokens_metadados_in']:,} + {r['tokens_metadados_out']:,}")
        self.stdout.write(f"Custo medio por busca:     {_usd(r['custo_medio_busca'])}{_brl(r['custo_medio_busca_brl'])}")
        self.stdout.write(f"Buscas: {r['total_buscas']} ({r['buscas_com_custo']} com custo, "
                          f"{r['buscas_sem_custo']} sem custo: modelo local/institucional)")
        if r["cotacao"]:
            self.stdout.write(f"Cotacao usada: US$ 1 = R$ {r['cotacao']['valor']:.4f} ({r['cotacao']['fonte']})")

        if r["gasto_por_modelo"]:
            self.stdout.write("\nPor modelo de IA (classificacao + metadados):")
            for m in r["gasto_por_modelo"]:
                custo = (f"{_usd(m['custo_usd'])}{_brl(m['custo_brl'])}" if m["tem_preco"]
                         else "sem custo (modelo local)")
                self.stdout.write(
                    f"  {m['modelo_ia']:<22} classif={m['classificacoes']:>6}  metad={m['metadados']:>5}  "
                    f"tokens={m['tin']:>11,} + {m['tout']:>9,}  {custo}"
                )

        if r["gasto_por_mes"]:
            self.stdout.write("\nEvolucao mensal (buscas com custo):")
            for m in r["gasto_por_mes"]:
                self.stdout.write(
                    f"  {m['mes']:%Y-%m}: {m['buscas']:>3} buscas, {_usd(m['gasto'])}{_brl(m['gasto_brl'])} "
                    f"(acumulado {_usd(m['acumulado'])})"
                )
