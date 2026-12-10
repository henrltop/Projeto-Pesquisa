"""Avaliacao cega: concordancia binaria, amostra estratificada e IA oculta antes do voto."""
from django.test import TestCase
from django.urls import reverse

from apps.core.tests import fabricas as f
from apps.validations.models import BlindItem, BlindSession
from apps.validations.sampling import criar_sessao


class ConcordanciaTests(TestCase):
    def _item(self, categoria_ia, decisao):
        sessao = BlindSession.objects.create(user=f.usuario(), tamanho_amostra=30)
        item = BlindItem(session=sessao, document=f.documento(), ordem=1, categoria_ia=categoria_ia,
                         decisao_humana=decisao)
        item.save()
        return item

    def test_binarizacao_e_concordancia_ao_salvar(self):
        casos = (
            ("relevante", "aprovado", "relevante", True),
            ("super_relevante", "ressalva", "relevante", True),
            ("duvidoso", "rejeitado", "nao_relevante", True),  # duvidoso conta como nao relevante
            ("irrelevante", "aprovado", "relevante", False),
            ("relevante", "rejeitado", "nao_relevante", False),
        )
        for categoria, decisao, binario, concorda in casos:
            with self.subTest(categoria=categoria, decisao=decisao):
                item = self._item(categoria, decisao)
                self.assertEqual((item.resultado_binario, item.concordancia), (binario, concorda))


class AmostraTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = f.usuario()
        for classe, n in (("super_relevante", 6), ("relevante", 6), ("duvidoso", 12), ("irrelevante", 12), ("erro", 5)):
            for i in range(n):
                f.classificacao(f.documento(), classe, justificativa=f"JUSTIFICATIVA-SECRETA-{classe}-{i}")

    def test_amostra_estratificada_por_categoria(self):
        sessao = criar_sessao(self.usuario, 30)
        itens = list(sessao.items.all())
        self.assertEqual(len(itens), 30)
        por_estrato = {"relevante": 0, "duvidoso": 0, "irrelevante": 0}
        for it in itens:
            por_estrato["relevante" if it.categoria_ia in ("super_relevante", "relevante") else it.categoria_ia] += 1
        self.assertEqual(por_estrato, {"relevante": 10, "duvidoso": 10, "irrelevante": 10})
        self.assertTrue(all(it.fonte == BlindItem.Fonte.SORTEADO for it in itens))
        self.assertEqual(sorted(it.ordem for it in itens), list(range(1, 31)))

    def test_classe_erro_nunca_entra_na_amostra(self):
        sessao = criar_sessao(self.usuario, 30)
        self.assertFalse(sessao.items.filter(categoria_ia="erro").exists())

    def test_classificacao_da_ia_nao_vai_para_a_tela_antes_do_voto(self):
        sessao = criar_sessao(self.usuario, 30)
        self.client.force_login(self.usuario)
        resposta = self.client.get(reverse("validations:review", args=[sessao.pk]))
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "revelada após o seu voto")
        self.assertNotContains(resposta, "JUSTIFICATIVA-SECRETA")
