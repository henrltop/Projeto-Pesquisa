"""Exportacao: quais documentos entram, CSV de 14 colunas e fichas DOCX."""
import csv
import io

import docx
from django.test import TestCase
from django.urls import reverse

from apps.core.tests import fabricas as f
from apps.documents.forms import COLUNAS_EXPORTACAO
from apps.documents.queries import documentos_aprovados_das_buscas


class ExportacaoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = f.usuario()
        cls.busca = f.busca(cls.usuario)
        cls.outra = f.busca(cls.usuario, termo="ensino técnico")
        cls.docs = {}
        for nome, decisao, com_meta in (
            ("super", "super_relevante", True), ("aprovado", "aprovado", True),
            ("ressalva", "ressalva", True), ("rejeitado", "rejeitado", True),
            ("sem_revisao", None, True), ("aprovado_sem_meta", "aprovado", False),
        ):
            doc = f.documento()
            f.classificacao(doc, busca=cls.busca)
            if com_meta:
                f.metadados(doc, numero_identificacao=f"Portaria {nome}")
            if decisao:
                f.revisao(doc, cls.usuario, decisao)
            cls.docs[nome] = doc
        # o mesmo documento tambem aparece em outra busca
        f.classificacao(cls.docs["aprovado"], busca=cls.outra)

    def test_entram_so_as_decisoes_favoraveis(self):
        ids = set(documentos_aprovados_das_buscas([self.busca.pk]).values_list("pk", flat=True))
        esperados = {self.docs[n].pk for n in ("super", "aprovado", "ressalva", "aprovado_sem_meta")}
        self.assertEqual(ids, esperados)

    def test_varias_buscas_sem_repetir_documento(self):
        docs = list(documentos_aprovados_das_buscas([self.busca.pk, self.outra.pk]))
        self.assertEqual(len(docs), len(set(d.pk for d in docs)))
        self.assertEqual(len(docs), 4)

    def test_csv_com_14_colunas_separador_e_bom(self):
        self.client.force_login(self.usuario)
        resposta = self.client.get(reverse("documents:exportar_csv") + f"?busca={self.busca.pk}")
        self.assertEqual(resposta.status_code, 200)
        conteudo = resposta.content.decode("utf-8")
        self.assertTrue(conteudo.startswith("﻿"))
        linhas = list(csv.reader(io.StringIO(conteudo.lstrip("﻿")), delimiter=";"))
        self.assertEqual(linhas[0], list(COLUNAS_EXPORTACAO))
        self.assertEqual(len(linhas[0]), 14)
        self.assertEqual(len(linhas) - 1, 4)  # so os aprovados

    def test_csv_exige_busca(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse("documents:exportar_csv")).status_code, 404)

    def test_fichas_so_para_documentos_com_metadados(self):
        self.client.force_login(self.usuario)
        resposta = self.client.get(reverse("documents:exportar_fichas") + f"?busca={self.busca.pk}")
        self.assertEqual(resposta.status_code, 200)
        texto = "\n".join(p.text for p in docx.Document(io.BytesIO(resposta.content)).paragraphs)
        self.assertEqual(texto.count("Como citar (ABNT)"), 3)  # super, aprovado, ressalva
        self.assertNotIn("Portaria rejeitado", texto)
