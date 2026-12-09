"""Pagina publica do documento: quem tem pagina, o que ela mostra e o PDF restrito ao ato."""
import tempfile
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.tests import fabricas as f


class PaginaPublicaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.revisora = f.usuario("revisora-secreta")
        cls.doc = f.documento(pagina=4)
        f.classificacao(cls.doc, "relevante", paginas_contexto="4,5")
        f.metadados(cls.doc)
        f.revisao(cls.doc, cls.revisora, "aprovado")

    def _url(self, doc):
        return reverse("documents:detail", args=[doc.pk])

    def test_documento_publico_abre_sem_login(self):
        resposta = self.client.get(self._url(self.doc))
        self.assertEqual(resposta.status_code, 200)
        self.assertTemplateUsed(resposta, "documents/detail_publico.html")
        self.assertContains(resposta, "Copiar citação (ABNT)")
        self.assertContains(resposta, "Acesse pelo celular")
        self.assertContains(resposta, "<svg")  # QR Code
        self.assertContains(resposta, "Autoriza o funcionamento de um curso técnico")  # resumo
        self.assertNotContains(resposta, "revisora-secreta")  # nada de dados internos

    def test_sem_revisao_favoravel_ou_sem_metadados_da_404(self):
        sem_revisao = f.documento()
        f.metadados(sem_revisao)
        rejeitado = f.documento()
        f.metadados(rejeitado)
        f.revisao(rejeitado, self.revisora, "rejeitado")
        sem_metadados = f.documento()
        f.revisao(sem_metadados, self.revisora, "aprovado")
        for doc in (sem_revisao, rejeitado, sem_metadados):
            with self.subTest(doc=doc.pk):
                self.assertEqual(self.client.get(self._url(doc)).status_code, 404)

    def test_ressalva_e_super_relevante_tambem_sao_publicos(self):
        for decisao in ("ressalva", "super_relevante"):
            doc = f.documento()
            f.metadados(doc)
            f.revisao(doc, self.revisora, decisao)
            with self.subTest(decisao=decisao):
                self.assertEqual(self.client.get(self._url(doc)).status_code, 200)

    def test_logado_ve_a_pagina_interna_na_mesma_url(self):
        self.client.force_login(self.revisora)
        # a pagina interna junta o texto das paginas do ato (4 e 5): simula a pagina 5
        with mock.patch("apps.core.pdf_text.texto_da_pagina", return_value="texto da página 5"):
            resposta = self.client.get(self._url(self.doc))
        self.assertEqual(resposta.status_code, 200)
        self.assertTemplateUsed(resposta, "documents/detail.html")

    def test_pdf_fora_do_ato_e_negado_ao_visitante(self):
        url = reverse("documents:pagina_pdf", args=[self.doc.pk, 9])
        with mock.patch("apps.core.iomat_client.baixar_pdf") as baixar:
            self.assertEqual(self.client.get(url).status_code, 404)
            baixar.assert_not_called()  # nega antes de baixar qualquer coisa

    @override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="lex-testes-"))
    def test_pdf_de_pagina_do_ato_e_servido(self):
        def baixar_falso(tipo, edicao, pagina, destino):
            Path(destino).write_bytes(b"%PDF-1.4 teste")
            return True

        for pagina in (4, 5):  # alvo + pagina de contexto do ato
            url = reverse("documents:pagina_pdf", args=[self.doc.pk, pagina])
            with self.subTest(pagina=pagina), mock.patch("apps.core.iomat_client.baixar_pdf", side_effect=baixar_falso):
                resposta = self.client.get(url)
                self.assertEqual(resposta.status_code, 200)
                self.assertEqual(resposta["Content-Type"], "application/pdf")
                resposta.close()
