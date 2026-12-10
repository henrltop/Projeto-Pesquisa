"""Previa (og:image) do documento publico: enquadramento do ato, geracao, cache e fallback."""
import tempfile
from io import BytesIO
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.core.tests import fabricas as f
from apps.documents import previa


def pdf_com_texto(caminho: Path, texto: str, x: int = 300, y: int = 600,
                  largura: int = 595, altura: int = 842) -> Path:
    """PDF minimo de 1 pagina com uma linha de texto (Helvetica 14) na posicao (x, y)."""
    conteudo = f"BT /F1 14 Tf {x} {y} Td ({texto}) Tj ET".encode("latin-1")
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {largura} {altura}] "
         f"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>").encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(conteudo) + conteudo + b"\nendstream",
    ]
    saida = bytearray(b"%PDF-1.4\n")
    posicoes = []
    for i, obj in enumerate(objetos, 1):
        posicoes.append(len(saida))
        saida += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    inicio_xref = len(saida)
    saida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    for p in posicoes:
        saida += b"%010d 00000 n \n" % p
    saida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%EOF\n" % (len(objetos) + 1, inicio_xref)
    caminho.write_bytes(bytes(saida))
    return caminho


class CaixaDoRecorteTests(SimpleTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pdf = pdf_com_texto(Path(self.tmp.name) / "pagina.pdf", "PORTARIA 45/2022")

    def _caixa(self, titulo):
        import pdfplumber

        with pdfplumber.open(str(self.pdf)) as pdf:
            return previa.caixa_do_recorte(pdf.pages[0], titulo)

    def test_enquadra_o_ato_pelo_numero(self):
        # "nº" nao existe no PDF: acha pelo numero (45/2022).
        x0, top, x1, bottom = self._caixa("Portaria nº 45/2022")
        self.assertAlmostEqual(x1 - x0, 595 * previa.FRACAO_LARGURA, places=1)
        self.assertAlmostEqual((bottom - top) / (x1 - x0), 630 / 1200, places=2)
        self.assertLess(x0, 300)            # o texto comeca em x=300 e cabe no recorte
        self.assertGreater(x1, 330)
        self.assertTrue(190 < top < 230)    # um pouco acima da linha (top do texto ~ 228)

    def test_sem_o_ato_na_pagina_usa_o_topo(self):
        x0, top, x1, bottom = self._caixa("Decreto nº 999/1999")
        self.assertEqual((x0, top, x1), (0, 0, 595))
        self.assertAlmostEqual(bottom, 595 * 630 / 1200, places=1)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="lex-teste-media-"))
class PreviaViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.revisora = f.usuario()
        cls.doc = f.documento(pagina=4)
        f.metadados(cls.doc)  # numero_identificacao "Portaria nº 45/2022"
        f.revisao(cls.doc, cls.revisora, "aprovado")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pdf = pdf_com_texto(Path(self.tmp.name) / "pagina.pdf", "PORTARIA 45/2022")
        previa.caminho_previa(self.doc).unlink(missing_ok=True)

    def _url(self, doc):
        return reverse("documents:previa", args=[doc.pk])

    def test_gera_jpeg_1200x630_e_guarda_em_cache(self):
        from PIL import Image

        with mock.patch("apps.documents.views._garantir_pdf_pagina", return_value=self.pdf) as garantir:
            resposta = self.client.get(self._url(self.doc))
            self.assertEqual(resposta.status_code, 200)
            self.assertEqual(resposta["Content-Type"], "image/jpeg")
            imagem = Image.open(BytesIO(b"".join(resposta.streaming_content)))
            self.assertEqual(imagem.size, (1200, 630))

            segunda = self.client.get(self._url(self.doc))
            self.assertEqual(segunda.status_code, 200)
            b"".join(segunda.streaming_content)
        self.assertEqual(garantir.call_count, 1)  # a segunda veio do cache, sem PDF
        self.assertTrue(previa.caminho_previa(self.doc).exists())

    def test_documento_nao_publico_da_404(self):
        rejeitado = f.documento()
        f.metadados(rejeitado)
        f.revisao(rejeitado, self.revisora, "rejeitado")
        self.assertEqual(self.client.get(self._url(rejeitado)).status_code, 404)

    def test_sem_pdf_redireciona_para_o_logo(self):
        with mock.patch("apps.documents.views._garantir_pdf_pagina", return_value=None):
            resposta = self.client.get(self._url(self.doc))
        self.assertEqual(resposta.status_code, 302)
        self.assertIn("logo-ifmt", resposta["Location"])
        self.assertFalse(previa.caminho_previa(self.doc).exists())

    def test_pagina_publica_usa_a_previa_no_cartao(self):
        resposta = self.client.get(reverse("documents:detail", args=[self.doc.pk]))
        self.assertContains(resposta, f'property="og:image" content="http://testserver{self._url(self.doc)}"')
        self.assertContains(resposta, '<meta property="og:image:width" content="1200">')
        self.assertContains(resposta, '<meta name="twitter:card" content="summary_large_image">')
