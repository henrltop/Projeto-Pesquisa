"""Citacao no padrao ABNT (NBR 6023) usada na pagina publica e nas fichas."""
from django.test import TestCase, override_settings

from apps.core.tests import fabricas as f
from apps.documents.forms import _citacao_abnt


@override_settings(SITE_URL="https://lex.exemplo.edu.br")
class CitacaoAbntTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.revisor = f.usuario()

    def _doc(self, decisao="aprovado", **metadados):
        doc = f.documento(nome_edicao="Edição 12345", pagina=4, data_pub="2022-03-10")
        meta = f.metadados(doc, **metadados)
        if decisao:
            f.revisao(doc, self.revisor, decisao)
        return doc, meta

    def test_formato_nbr_6023(self):
        doc, meta = self._doc()
        citacao = _citacao_abnt(doc, meta)
        esperado = (
            "MATO GROSSO. Secretaria de Estado de Educação. Portaria nº 45/2022, de 5 de março de 2022. "
            "Dispõe sobre o curso técnico. Diário Oficial do Estado de Mato Grosso (IOMAT), Cuiabá, "
            "ed. 12345, p. 4, 10 mar. 2022. "
            f"Disponível em: https://lex.exemplo.edu.br/documentos/{doc.pk}/. Acesso em: "
        )
        self.assertTrue(citacao.startswith(esperado), citacao)

    def test_jurisdicao_municipal(self):
        doc, meta = self._doc(ente_emissor="Prefeitura Municipal de Diamantino")
        self.assertTrue(_citacao_abnt(doc, meta).startswith("DIAMANTINO. Prefeitura Municipal de Diamantino."))

    def test_governo_do_estado_nao_repete_o_orgao(self):
        doc, meta = self._doc(ente_emissor="Governo do Estado de Mato Grosso")
        self.assertTrue(_citacao_abnt(doc, meta).startswith("MATO GROSSO. Portaria nº 45/2022"))

    def test_data_ja_embutida_no_numero_nao_duplica(self):
        doc, meta = self._doc(numero_identificacao="Portaria nº 210 de 07 de dezembro de 2004", data_emissao="07/12/2004")
        self.assertEqual(_citacao_abnt(doc, meta).count("2004"), 1)

    def test_sem_revisao_favoravel_nao_ha_citacao(self):
        for decisao in (None, "rejeitado"):
            doc, meta = self._doc(decisao=decisao)
            with self.subTest(decisao=decisao):
                self.assertIsNone(_citacao_abnt(doc, meta))
