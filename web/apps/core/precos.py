"""Custo estimado das chamadas de IA, pelo preco do modelo que fez cada chamada.

Ponto unico do calculo (busca, metadados e painel de gastos). O preco vem de
settings.OPENAI_PRECOS_POR_MODELO; modelo fora da tabela cai em
settings.OPENAI_PRECO_*_POR_1M.
"""
from decimal import Decimal

from django.conf import settings

_UM_MILHAO = Decimal(1_000_000)


def preco_do_modelo(modelo: str | None) -> tuple[Decimal, Decimal]:
    """(input, output) em USD por 1 milhao de tokens."""
    tabela = getattr(settings, "OPENAI_PRECOS_POR_MODELO", {})
    if modelo in tabela:
        entrada, saida = tabela[modelo]
    else:
        entrada = getattr(settings, "OPENAI_PRECO_INPUT_POR_1M", "0.75")
        saida = getattr(settings, "OPENAI_PRECO_OUTPUT_POR_1M", "4.50")
    return Decimal(str(entrada)), Decimal(str(saida))


def custo_usd(tokens_input: int | None, tokens_output: int | None, modelo: str | None) -> Decimal:
    entrada, saida = preco_do_modelo(modelo)
    total = (Decimal(tokens_input or 0) / _UM_MILHAO) * entrada + (Decimal(tokens_output or 0) / _UM_MILHAO) * saida
    return total.quantize(Decimal("0.0001"))
