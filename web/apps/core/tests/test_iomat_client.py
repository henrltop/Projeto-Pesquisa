"""Busca na API do IOMAT -- inclui a regressao da paginacao corrigida em fe92457
(a API pagina por "pagina", base 0; com "page" cada ano parava em 10 documentos)."""
from unittest import mock

from django.test import SimpleTestCase

from apps.core.iomat_client import buscar_por_ano


def _pagina(docs):
    return {"data": [{"hits": {"total": {"value": 0}, "hits": [
        {"_source": {"diario_id": d, "pagina": 1, "year": 2001, "conteudo": f"texto {d}", "data": "2001-01-01"}}
        for d in docs
    ]}}]}


def _api_falsa(total, paginas):
    """Primeira chamada (sem 'pagina') devolve o total; depois, uma lista de docs por pagina."""
    chamadas = []

    def request_json(url, params):
        chamadas.append(dict(params))
        if "pagina" not in params:
            return {"data": [{"hits": {"total": {"value": total}, "hits": []}}]}
        i = params["pagina"]
        return _pagina(paginas[i] if i < len(paginas) else [])

    return request_json, chamadas


@mock.patch("apps.core.iomat_client.time.sleep")
class BuscarPorAnoTests(SimpleTestCase):
    def test_percorre_todas_as_paginas_a_partir_de_zero(self, _sleep):
        paginas = [[f"{p}{i}" for i in range(10)] for p in range(2)] + [["20", "21", "22", "23", "24"]]
        api, chamadas = _api_falsa(25, paginas)
        with mock.patch("apps.core.iomat_client._request_json", side_effect=api):
            hits = list(buscar_por_ano("formação profissional", 2001))
        self.assertEqual(len(hits), 25)  # com o defeito antigo, so 10
        self.assertEqual([c["pagina"] for c in chamadas[1:]], [0, 1, 2])
        self.assertTrue(all("page" not in c for c in chamadas))

    def test_busca_exata_poe_o_termo_entre_aspas(self, _sleep):
        for exata, esperado in ((True, '"formação profissional"'), (False, "formação profissional")):
            api, chamadas = _api_falsa(1, [["1"]])
            with self.subTest(exata=exata), mock.patch("apps.core.iomat_client._request_json", side_effect=api):
                list(buscar_por_ano("formação profissional", 2001, exata=exata))
                self.assertEqual(chamadas[0]["q"], esperado)

    def test_para_quando_a_api_repete_os_mesmos_resultados(self, _sleep):
        mesmos = [f"9{i}" for i in range(10)]
        api, chamadas = _api_falsa(50, [mesmos] * 5)
        with mock.patch("apps.core.iomat_client._request_json", side_effect=api), \
                self.assertLogs("apps.core.iomat_client", level="WARNING") as logs:
            hits = list(buscar_por_ano("termo", 2001))
        self.assertEqual(len(hits), 10)
        self.assertEqual(len(chamadas), 1 + 4)  # 1 pagina nova + 3 repetidas e para
        self.assertTrue(any("retornou 10 de 50" in m for m in logs.output))

    def test_monta_o_documento_com_link_oficial(self, _sleep):
        api, _ = _api_falsa(1, [["555"]])
        with mock.patch("apps.core.iomat_client._request_json", side_effect=api):
            (hit,) = list(buscar_por_ano("termo", 2001))
        self.assertEqual((hit.edicao_id, hit.pagina, hit.ano, hit.texto_bruto), ("555", 1, 2001, "texto 555"))
        self.assertIn("/pdf/555#/p:1/e:555", hit.link)
