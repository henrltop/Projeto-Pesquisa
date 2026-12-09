"""Cada tela principal abre (status 200) e as internas exigem login."""
from django.test import TestCase
from django.urls import reverse

from apps.core.tests import fabricas as f


class TelasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = f.usuario()
        cls.busca = f.busca(cls.usuario)
        cls.doc = f.documento()
        f.classificacao(cls.doc, "relevante", busca=cls.busca)

    def test_telas_internas_abrem_com_login(self):
        self.client.force_login(self.usuario)
        urls = [
            reverse("dashboard:home"),
            reverse("searches:list"),
            reverse("searches:new"),
            reverse("searches:detail", args=[self.busca.pk]),
            reverse("documents:list"),
            reverse("documents:list") + f"?busca={self.busca.pk}",
            reverse("documents:detail", args=[self.doc.pk]),
            reverse("documents:exportar"),
            reverse("reviews:queue"),
            reverse("reviews:review", args=[self.doc.pk]),
            reverse("validations:config"),
            reverse("accounts:profile"),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_telas_internas_exigem_login(self):
        for nome in ("dashboard:home", "searches:list", "documents:list", "reviews:queue", "validations:config"):
            with self.subTest(tela=nome):
                resposta = self.client.get(reverse(nome))
                self.assertEqual(resposta.status_code, 302)
                self.assertIn(reverse("accounts:login"), resposta["Location"])

    def test_paginas_publicas_abrem_sem_login(self):
        self.assertEqual(self.client.get(reverse("public:home")).status_code, 200)
        self.assertEqual(self.client.get(reverse("accounts:login")).status_code, 200)

    def test_painel_mostra_gastos_em_reais(self):
        self.client.force_login(self.usuario)
        resposta = self.client.get(reverse("dashboard:home"))
        self.assertContains(resposta, "Gastos com IA")
        self.assertContains(resposta, "US$ 1 = R$")  # cotacao fixa dos testes
