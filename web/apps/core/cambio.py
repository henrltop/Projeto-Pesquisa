"""Cotacao do dolar para mostrar os gastos com IA tambem em reais.

Ordem: COTACAO_USD_BRL do .env (valor fixo, sem rede) -> PTAX de venda do Banco
Central (API publica Olinda), a mais recente dos ultimos 10 dias, guardada em cache
por 12 h. Sem nenhuma das duas, devolve None e o painel mostra so o valor em dolar.
"""
from __future__ import annotations

import datetime as dt
import logging
import urllib.parse
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

_URL_PTAX = (
    "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
    "CotacaoDolarPeriodo(dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)"
)
_CHAVE_CACHE = "cambio:cotacao_usd_brl"
_FALHOU = "falhou"


def cotacao_usd_brl() -> dict | None:
    """{"valor": Decimal, "fonte": str} ou None."""
    fixa = (getattr(settings, "COTACAO_USD_BRL", "") or "").strip().replace(",", ".")
    if fixa:
        try:
            return {"valor": Decimal(fixa), "fonte": "cotação fixa do .env"}
        except InvalidOperation:
            logger.warning("COTACAO_USD_BRL invalida (%r); usando a PTAX.", fixa)

    em_cache = cache.get(_CHAVE_CACHE)
    if em_cache == _FALHOU:
        return None
    if em_cache:
        return em_cache

    hoje = timezone.localdate()
    params = {
        "@dataInicial": f"'{hoje - dt.timedelta(days=10):%m-%d-%Y}'",
        "@dataFinalCotacao": f"'{hoje:%m-%d-%Y}'",
        "$format": "json",
        "$orderby": "dataHoraCotacao desc",
        "$top": "1",
    }
    # A API OData exige @, $ e ' sem codificar na query string.
    url = _URL_PTAX + "?" + urllib.parse.urlencode(params, safe="@$'", quote_via=urllib.parse.quote)
    try:
        resposta = requests.get(url, timeout=3)
        resposta.raise_for_status()
        item = resposta.json()["value"][0]
        data = dt.date.fromisoformat(item["dataHoraCotacao"][:10])
        cotacao = {"valor": Decimal(str(item["cotacaoVenda"])), "fonte": f"PTAX de {data:%d/%m/%Y}"}
    except Exception:  # noqa: BLE001 -- sem cotacao, o painel segue so em dolar
        logger.warning("Nao foi possivel obter a cotacao PTAX do dolar.", exc_info=True)
        cache.set(_CHAVE_CACHE, _FALHOU, 30 * 60)  # evita esperar o timeout a cada acesso
        return None

    cache.set(_CHAVE_CACHE, cotacao, 12 * 60 * 60)
    return cotacao
