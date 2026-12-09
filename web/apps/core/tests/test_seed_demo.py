"""seed_demo: so roda em desenvolvimento (cria usuarios com senha conhecida e o --limpar
apaga TODOS os dados)."""
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from apps.core.tests import fabricas as f
from apps.documents.models import Document


class SeedDemoTests(TestCase):
    @override_settings(DEBUG=False)
    def test_recusa_rodar_em_producao_e_nao_apaga_nada(self):
        doc = f.documento()
        with self.assertRaises(CommandError):
            call_command("seed_demo", "--limpar")
        self.assertTrue(Document.objects.filter(pk=doc.pk).exists())

    @override_settings(DEBUG=True)
    def test_roda_em_desenvolvimento(self):
        call_command("seed_demo", "--docs", "6", stdout=StringIO())
        self.assertTrue(Document.objects.exists())
