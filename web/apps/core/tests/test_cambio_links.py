"""Cotacao do dolar (apps.core.cambio) e links publicos (apps.core.links)."""
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, override_settings

from apps.core.cambio import cotacao_usd_brl
from apps.core.links import descricao_curta, url_absoluta

PTAX = {"value": [{"cotacaoCompra": 5.6847, "cotacaoVenda": 5.6853, "dataHoraCotacao": "2026-12-09 13:04:38.045005"}]}


class CotacaoTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @override_settings(COTACAO_USD_BRL="5,70")
    def test_valor_fixo_do_env_aceita_virgula(self):
        with mock.patch("apps.core.cambio.requests.get") as get:
            self.assertEqual(cotacao_usd_brl()["valor"], Decimal("5.70"))
            get.assert_not_called()

    @override_settings(COTACAO_USD_BRL="")
    def test_ptax_do_banco_central_com_cache(self):
        resposta = mock.Mock(**{"json.return_value": PTAX})
        with mock.patch("apps.core.cambio.requests.get", return_value=resposta) as get:
            cot = cotacao_usd_brl()
            self.assertEqual(cot, {"valor": Decimal("5.6853"), "fonte": "PTAX de 09/12/2026"})
            cotacao_usd_brl()
            self.assertEqual(get.call_count, 1)  # a segunda vem do cache
            url = get.call_args.args[0]
            self.assertIn("@dataInicial='", url)  # a API exige @, $ e ' sem codificar
            self.assertIn("$format=json", url)

    @override_settings(COTACAO_USD_BRL="")
    def test_sem_rede_devolve_none_sem_repetir_a_tentativa(self):
        with mock.patch("apps.core.cambio.requests.get", side_effect=TimeoutError("sem rede")) as get, \
                self.assertLogs("apps.core.cambio", level="WARNING"):
            self.assertIsNone(cotacao_usd_brl())
            self.assertIsNone(cotacao_usd_brl())
        self.assertEqual(get.call_count, 1)


class LinksTests(SimpleTestCase):
    @override_settings(SITE_URL="https://lex.exemplo.edu.br")
    def test_site_url_tem_prioridade(self):
        pedido = RequestFactory().get("/")
        self.assertEqual(url_absoluta("/documentos/7/", pedido), "https://lex.exemplo.edu.br/documentos/7/")

    @override_settings(SITE_URL="")
    def test_sem_site_url_usa_a_requisicao_ou_fica_relativa(self):
        self.assertEqual(url_absoluta("/documentos/7/", RequestFactory().get("/")), "http://testserver/documentos/7/")
        self.assertEqual(url_absoluta("/documentos/7/"), "/documentos/7/")

    def test_descricao_curta(self):
        self.assertEqual(descricao_curta("  Autoriza   o curso.  "), "Autoriza o curso.")
        longa = descricao_curta("palavra " * 100, limite=50)
        self.assertLessEqual(len(longa), 50)
        self.assertTrue(longa.endswith("…"))
        self.assertFalse(longa.startswith(" "))
