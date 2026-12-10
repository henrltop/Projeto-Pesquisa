"""Linha do tempo da home publica: quais atos entram, ordem, filtros, HTMX e marcos."""
from datetime import timedelta

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.core.tests import fabricas as f
from apps.public.linha_do_tempo import grupo_do_tipo
from apps.reviews.models import Review


class LinhaDoTempoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.revisora = f.usuario("revisora-secreta")

        # ---- Publicos (ultima revisao favoravel + metadados) ----
        cls.resolucao = f.documento(ano=1976, data_pub="")  # sem data: mostra so o ano
        f.metadados(cls.resolucao, tipo_ato="Resolução", numero_identificacao="Resolução nº 12/1976",
                    ementa="Aprova o curso técnico em Contabilidade.",
                    resumo_verbete="Curso técnico em Contabilidade em Cuiabá.",
                    ente_emissor="Conselho Estadual de Educação")
        f.revisao(cls.resolucao, cls.revisora, "aprovado")

        cls.lei = f.documento(ano=1996, data_pub="1996-05-10")
        f.metadados(cls.lei, tipo_ato="Lei", numero_identificacao="Lei nº 6.789/1996",
                    ementa="Cria a Escola Técnica Estadual de Rondonópolis.",
                    resumo_verbete="Criação de unidade de ensino.",
                    ente_emissor="Assembleia Legislativa")
        f.revisao(cls.lei, cls.revisora, "super_relevante")

        cls.portaria = f.documento(ano=1996, data_pub="01/02/1996")
        f.metadados(cls.portaria, tipo_ato="Portaria", numero_identificacao="Portaria nº 33/1996",
                    ementa="Autoriza o curso de Agropecuária.",
                    resumo_verbete="Curso agrícola no interior.",
                    ente_emissor="Secretaria de Estado de Educação")
        f.revisao(cls.portaria, cls.revisora, "ressalva")

        # ---- Fora da linha do tempo ----
        rejeitado = f.documento(ano=1980)
        f.metadados(rejeitado, numero_identificacao="Decreto nº 999/1980")
        f.revisao(rejeitado, cls.revisora, "rejeitado")

        f.revisao(f.documento(ano=1985, nome_edicao="Edição 77777"), cls.revisora, "aprovado")  # sem metadados

        sem_revisao = f.documento(ano=1985)
        f.metadados(sem_revisao, numero_identificacao="Portaria nº 555/1985")

        # Aprovado e depois rejeitado: vale a ultima revisao (a pagina publica dele da 404).
        mudou_de_ideia = f.documento(ano=1990)
        f.metadados(mudou_de_ideia, numero_identificacao="Decreto nº 888/1990")
        primeira = f.revisao(mudou_de_ideia, cls.revisora, "aprovado")
        Review.objects.filter(pk=primeira.pk).update(created_at=primeira.created_at - timedelta(days=1))
        f.revisao(mudou_de_ideia, cls.revisora, "rejeitado")

    def _home(self, **params):
        return self.client.get(reverse("public:home"), params)

    def test_mostra_so_atos_com_pagina_publica(self):
        resposta = self._home()
        self.assertContains(resposta, 'id="linha-do-tempo"')
        for texto in ("Resolução nº 12/1976", "Lei nº 6.789/1996", "Portaria nº 33/1996"):
            self.assertContains(resposta, texto)
        for texto in ("Decreto nº 999/1980", "Edição 77777", "Portaria nº 555/1985", "Decreto nº 888/1990"):
            self.assertNotContains(resposta, texto)
        self.assertNotContains(resposta, "revisora-secreta")
        self.assertContains(resposta, reverse("documents:detail", args=[self.lei.pk]))

    def test_ordem_cronologica_e_datas(self):
        html = self._home().content.decode()
        self.assertLess(html.index("Resolução nº 12/1976"), html.index("Portaria nº 33/1996"))
        self.assertLess(html.index("Portaria nº 33/1996"), html.index("Lei nº 6.789/1996"))  # 01/02 antes de 10/05
        self.assertIn("01/02/1996", html)
        self.assertIn("10/05/1996", html)
        self.assertNotIn("01/01/1976", html)  # sem data_pub: so o ano, sem inventar o dia

    def test_marcos_nacionais_sem_filtro(self):
        resposta = self._home()
        self.assertContains(resposta, "Marco nacional")
        self.assertContains(resposta, "Lei nº 9.394/1996")
        self.assertContains(resposta, "Constituição Federal de 1988")

    def test_filtro_por_decada(self):
        resposta = self._home(decada="1990")
        self.assertContains(resposta, "Lei nº 6.789/1996")
        self.assertContains(resposta, "Portaria nº 33/1996")
        self.assertNotContains(resposta, "Resolução nº 12/1976")
        self.assertContains(resposta, "Lei nº 9.394/1996")  # marco da decada
        self.assertNotContains(resposta, "Lei nº 5.692/1971")  # marco de outra decada
        self.assertContains(resposta, "2 de 3 atos")

    def test_filtro_por_tipo_esconde_marcos(self):
        resposta = self._home(tipo="lei")
        self.assertContains(resposta, "Lei nº 6.789/1996")
        self.assertNotContains(resposta, "Portaria nº 33/1996")
        self.assertNotContains(resposta, "Resolução nº 12/1976")
        self.assertNotContains(resposta, "Marco nacional")

    def test_busca_por_palavra_ignora_acento_e_caixa(self):
        resposta = self._home(q="CONTABILIDADE")
        self.assertContains(resposta, "Resolução nº 12/1976")
        self.assertNotContains(resposta, "Lei nº 6.789/1996")

        resposta = self._home(q="escola tecnica")
        self.assertContains(resposta, "Lei nº 6.789/1996")
        self.assertNotContains(resposta, "Resolução nº 12/1976")
        self.assertNotContains(resposta, "Portaria nº 33/1996")

        self.assertContains(self._home(q="xyzzy inexistente"), "Nenhum ato encontrado com esses filtros.")

    def test_filtros_invalidos_sao_ignorados(self):
        resposta = self._home(decada="1995", tipo="abc")
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Resolução nº 12/1976")
        self.assertContains(resposta, "Lei nº 6.789/1996")
        self.assertContains(resposta, "3 atos")

    def test_htmx_devolve_so_o_resultado(self):
        resposta = self.client.get(reverse("public:home"), {"decada": "1990"},
                                   HTTP_HX_REQUEST="true", HTTP_HX_TARGET="linha-resultado")
        self.assertEqual(resposta.status_code, 200)
        self.assertTemplateUsed(resposta, "public/_linha_resultado.html")
        self.assertContains(resposta, 'id="linha-resultado"')
        self.assertContains(resposta, "Lei nº 6.789/1996")
        self.assertNotContains(resposta, "<html")
        self.assertNotContains(resposta, "Densidade de relevantes")

    def test_mini_grafico_por_ano(self):
        resposta = self._home()
        self.assertContains(resposta, 'href="#ano-1976"')
        self.assertContains(resposta, 'id="ano-1996"')
        self.assertContains(resposta, 'title="1996: 2 atos"')
        self.assertContains(resposta, 'title="1980: nenhum ato"')
        # Posicao do rotulo com ponto: em pt-BR o Django escreveria "21,43%" e o CSS ignoraria.
        self.assertContains(resposta, "left:21.43%")

    def test_pagina_publica_do_documento_aponta_para_a_linha_do_tempo(self):
        resposta = self.client.get(reverse("documents:detail", args=[self.lei.pk]))
        self.assertContains(resposta, reverse("public:home") + "#linha-do-tempo")


class LinhaDoTempoVaziaTests(TestCase):
    def test_sem_documento_publico_nao_mostra_a_secao(self):
        resposta = self.client.get(reverse("public:home"))
        self.assertEqual(resposta.status_code, 200)
        self.assertNotContains(resposta, 'id="linha-do-tempo"')


class GrupoDoTipoTests(SimpleTestCase):
    def test_agrupa_pelo_prefixo_sem_acento(self):
        casos = {
            "Lei": "lei",
            "Lei Complementar": "lei",
            "Resolução": "resolucao",
            "RESOLUCAO": "resolucao",
            "Decreto-Lei": "decreto",
            "Portaria": "portaria",
            "Parecer": "parecer",
            "Ata": "outros",
            "": "outros",
            None: "outros",
        }
        for tipo_ato, grupo in casos.items():
            with self.subTest(tipo_ato=tipo_ato):
                self.assertEqual(grupo_do_tipo(tipo_ato), grupo)
