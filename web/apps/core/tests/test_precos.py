"""Regra unica de custo (apps.core.precos) e resumo de gastos do painel e do comando."""
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from apps.core import precos
from apps.core.tests import fabricas as f


class RegraDePrecoTests(SimpleTestCase):
    def test_modelos_da_tabela_tem_preco(self):
        self.assertTrue(precos.tem_preco("gpt-6-luna"))
        self.assertTrue(precos.tem_preco("gpt-5.4-mini"))
        self.assertFalse(precos.tem_preco("qwen3:8b"))
        self.assertFalse(precos.tem_preco(""))

    def test_custo_pelo_preco_do_modelo(self):
        self.assertEqual(precos.custo_usd(1_000_000, 1_000_000, "gpt-6-luna"), Decimal("0.6000"))
        self.assertEqual(precos.custo_usd(1_000_000, 0, "gpt-5.4-mini"), Decimal("0.7500"))

    def test_modelo_local_fica_sem_custo(self):
        self.assertIsNone(precos.custo_usd(5000, 100, "qwen3:8b"))

    def test_tokens_vazios_custam_zero(self):
        self.assertEqual(precos.custo_usd(None, None, "gpt-6-luna"), Decimal("0.0000"))


class ResumoGastosTests(TestCase):
    """Cotacao fixa em R$ 5,00 (config/settings/test.py)."""

    @classmethod
    def setUpTestData(cls):
        u = f.usuario()
        paga = f.busca(u, custo_estimado_usd=Decimal("0.0100"))
        local = f.busca(u, termo="ensino técnico", custo_estimado_usd=None)
        for _ in range(2):
            f.classificacao(f.documento(), busca=paga, modelo="gpt-5.4-mini", tokens_input=1000, tokens_output=100)
        f.classificacao(f.documento(), busca=local, modelo="qwen3:8b", tokens_input=500, tokens_output=50)
        f.metadados(f.documento(), modelo_ia="gpt-6-luna", tokens_input=1_000_000, tokens_output=0)  # US$ 0,10
        f.metadados(f.documento(), modelo_ia="qwen3:8b", tokens_input=800, tokens_output=80)  # sem custo
        f.metadados(f.documento(), modelo_ia="gpt-6-luna", tokens_input=1000, tokens_output=0)  # US$ 0,0001

    def test_total_e_classificacao_mais_metadados(self):
        r = precos.resumo_gastos()
        self.assertEqual(r["gasto_classificacao"], Decimal("0.0100"))
        self.assertEqual(r["gasto_metadados"], Decimal("0.1001"))
        self.assertEqual(r["gasto_total"], Decimal("0.1101"))
        self.assertEqual((r["buscas_com_custo"], r["buscas_sem_custo"]), (1, 1))

    def test_soma_por_modelo_bate_com_o_total_e_modelo_local_sem_custo(self):
        r = precos.resumo_gastos()
        por_modelo = {m["modelo_ia"]: m for m in r["gasto_por_modelo"]}
        self.assertIsNone(por_modelo["qwen3:8b"]["custo_usd"])
        self.assertFalse(por_modelo["qwen3:8b"]["tem_preco"])
        self.assertEqual((por_modelo["qwen3:8b"]["classificacoes"], por_modelo["qwen3:8b"]["metadados"]), (1, 1))
        soma = sum(m["custo_usd"] for m in r["gasto_por_modelo"] if m["custo_usd"] is not None)
        self.assertEqual(soma, r["gasto_total"])

    def test_valores_em_reais(self):
        r = precos.resumo_gastos()
        self.assertEqual(r["cotacao"]["valor"], Decimal("5.00"))
        self.assertEqual(r["gasto_total_brl"], Decimal("0.55"))
        por_modelo = {m["modelo_ia"]: m for m in r["gasto_por_modelo"]}
        self.assertIsNone(por_modelo["qwen3:8b"]["custo_brl"])

    def test_comando_analise_gastos_mostra_os_mesmos_numeros(self):
        saida = StringIO()
        call_command("analise_gastos", stdout=saida)
        texto = saida.getvalue()
        self.assertIn("US$ 0.1101", texto)
        self.assertIn("sem custo (modelo local)", texto)


class ResumoValorPequenoTests(TestCase):
    def test_menos_de_um_centavo_vira_traco_no_comando(self):
        f.metadados(f.documento(), modelo_ia="gpt-6-luna", tokens_input=1000, tokens_output=0)  # US$ 0,0001
        saida = StringIO()
        call_command("analise_gastos", stdout=saida)
        self.assertIn("(~ R$ -)", saida.getvalue())
