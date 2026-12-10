"""Revisao humana: justificativa ao discordar, fila de pendentes e sobrescrita."""
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from apps.core.tests import fabricas as f
from apps.reviews.forms import ReviewForm
from apps.reviews.models import Review
from apps.reviews.queries import fila_pendentes_qs


class JustificativaTests(TestCase):
    def _form(self, ia, decisao, comentario=""):
        return ReviewForm({"decisao": decisao, "comentario": comentario}, classificacao_ia=ia)

    def test_concordar_dispensa_justificativa(self):
        for ia, decisao in (("super_relevante", "super_relevante"), ("relevante", "aprovado"), ("irrelevante", "rejeitado")):
            with self.subTest(ia=ia):
                self.assertTrue(self._form(ia, decisao).is_valid())

    def test_discordar_exige_justificativa(self):
        for ia, decisao in (("relevante", "rejeitado"), ("relevante", "ressalva"), ("irrelevante", "aprovado")):
            with self.subTest(ia=ia, decisao=decisao):
                form = self._form(ia, decisao)
                self.assertFalse(form.is_valid())
                self.assertIn("comentario", form.errors)
                self.assertTrue(self._form(ia, decisao, "Motivo da divergência.").is_valid())

    def test_duvidoso_nao_tem_opcao_concordante(self):
        self.assertTrue(self._form("duvidoso", "rejeitado").is_valid())


class TelaDeRevisaoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ana = f.usuario()
        cls.bia = f.usuario()

    def setUp(self):
        self.doc = f.documento()
        f.classificacao(self.doc, "relevante")
        self.url = reverse("reviews:review", args=[self.doc.pk])

    @mock.patch("apps.reviews.views.dispatch_gerar_metadados")
    def test_discordar_sem_justificativa_nao_salva(self, dispatch):
        self.client.force_login(self.ana)
        resposta = self.client.post(self.url, {"decisao": "rejeitado", "comentario": ""})
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Review.objects.filter(document=self.doc).exists())
        dispatch.assert_not_called()

    @mock.patch("apps.reviews.views.dispatch_gerar_metadados")
    def test_aprovar_salva_e_dispara_os_metadados(self, dispatch):
        self.client.force_login(self.ana)
        resposta = self.client.post(self.url, {"decisao": "aprovado", "comentario": ""})
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(Review.objects.get(document=self.doc).decisao, "aprovado")
        dispatch.assert_called_once_with(self.doc.pk, self.ana.pk)

    @mock.patch("apps.reviews.views.dispatch_gerar_metadados")
    def test_nova_decisao_sobrescreve_a_anterior(self, _dispatch):
        f.revisao(self.doc, self.ana, "aprovado")
        self.client.force_login(self.bia)
        self.client.post(self.url, {"decisao": "rejeitado", "comentario": "Não trata de curso técnico."})
        revisao = Review.objects.get(document=self.doc)  # continua uma so
        self.assertEqual((revisao.decisao, revisao.revisor), ("rejeitado", self.bia))


class FilaDePendentesTests(TestCase):
    def test_so_duvidosos_mais_recentes_e_sem_revisao(self):
        u = f.usuario()
        pendente = f.documento()
        f.classificacao(pendente, "duvidoso")
        ja_revisado = f.documento()
        f.classificacao(ja_revisado, "duvidoso")
        f.revisao(ja_revisado, u, "rejeitado")
        reclassificado = f.documento()
        f.classificacao(reclassificado, "duvidoso", minutos_atras=10)
        f.classificacao(reclassificado, "relevante")
        com_erro = f.documento()
        f.classificacao(com_erro, "erro")
        self.assertEqual(list(fila_pendentes_qs().values_list("pk", flat=True)), [pendente.pk])
